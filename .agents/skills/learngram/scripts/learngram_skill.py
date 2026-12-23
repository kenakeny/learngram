#!/usr/bin/env python3
"""Stdlib-only JSON CLI bridge for the Learngram Agent Skill.

Runs from any workspace with plain Python 3.10+ (zero third-party dependencies).
Reads configuration from:
  1. CLI flags (--api-url, --home)
  2. Environment variables (LEARNGRAM_API_URL, LEARNGRAM_HOME)
  3. Optional ~/.learngram-skill.json (written by install_skill.py)
  4. Defaults (http://localhost:8000, repo root auto-detection)

Always emits a single JSON document to stdout. Exits 0 on success, 1 on error.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

DEFAULT_API_URL = "http://localhost:8000"
CONFIG_FILE = Path.home() / ".learngram-skill.json"
STARTUP_HINT = (
    "Start Postgres and the Learngram API from your learngram repo:\n"
    "  docker compose -f db/docker-compose.yml up -d\n"
    "  uv run --package learngram-api uvicorn learngram_api.main:app --reload --port 8000"
)


def load_saved_config() -> dict[str, Any]:
    if CONFIG_FILE.is_file():
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {}


def resolve_api_url(explicit: str | None = None) -> str:
    if explicit:
        return explicit.rstrip("/")
    env_url = os.environ.get("LEARNGRAM_API_URL", "").strip()
    if env_url:
        return env_url.rstrip("/")
    saved = load_saved_config().get("api_url", "")
    if isinstance(saved, str) and saved.strip():
        return saved.strip().rstrip("/")
    return DEFAULT_API_URL


def resolve_home(explicit: str | None = None) -> Path | None:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit))
    env_home = os.environ.get("LEARNGRAM_HOME", "").strip()
    if env_home:
        candidates.append(Path(env_home))
    saved = load_saved_config().get("learngram_home", "")
    if isinstance(saved, str) and saved.strip():
        candidates.append(Path(saved.strip()))

    # Auto-detect from script location (.agents/skills/learngram/scripts/learngram_skill.py)
    script_repo = Path(__file__).resolve().parents[4]
    candidates.append(script_repo)
    candidates.append(Path.cwd())

    for cand in candidates:
        if (cand / "services" / "ingestion").is_dir() and (cand / "pyproject.toml").is_file():
            return cand
    return None


def _emit(payload: dict[str, Any] | list[Any], exit_code: int = 0) -> int:
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return exit_code


def _request_json(
    api_url: str,
    method: str,
    path: str,
    *,
    params: dict[str, Any] | None = None,
    body: dict[str, Any] | None = None,
    timeout: float = 20.0,
) -> tuple[int, Any]:
    url = f"{api_url}{path}"
    if params:
        filtered = {k: v for k, v in params.items() if v is not None}
        if filtered:
            url = f"{url}?{urllib.parse.urlencode(filtered)}"

    data: bytes | None = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(raw)
        except json.JSONDecodeError:
            detail = raw
        return exc.code, {"error": f"HTTP {exc.code}", "detail": detail, "url": url}
    except urllib.error.URLError as exc:
        return 0, {
            "error": f"Cannot reach Learngram API at {api_url}: {exc.reason}",
            "hint": STARTUP_HINT,
        }


def _build_multipart(field_name: str, file_path: Path) -> tuple[bytes, str]:
    boundary = f"----LearngramSkillBoundary{uuid.uuid4().hex}"
    content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
    file_bytes = file_path.read_bytes()

    parts = [
        f"--{boundary}\r\n".encode("utf-8"),
        (
            f'Content-Disposition: form-data; name="{field_name}"; '
            f'filename="{file_path.name}"\r\n'
        ).encode("utf-8"),
        f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
        file_bytes,
        f"\r\n--{boundary}--\r\n".encode("utf-8"),
    ]
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def _upload_file(api_url: str, file_path: Path, timeout: float = 60.0) -> tuple[int, Any]:
    body, content_type = _build_multipart("file", file_path)
    url = f"{api_url}/ingest"
    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": content_type, "Accept": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            detail = json.loads(raw)
        except json.JSONDecodeError:
            detail = raw
        return exc.code, {"error": f"HTTP {exc.code}", "detail": detail, "url": url}
    except urllib.error.URLError as exc:
        return 0, {
            "error": f"Cannot reach Learngram API at {api_url}: {exc.reason}",
            "hint": STARTUP_HINT,
        }


def _poll_job(api_url: str, job_id: str, timeout_s: float = 300.0, interval_s: float = 2.0) -> tuple[int, Any]:
    deadline = time.monotonic() + timeout_s
    while True:
        status, payload = _request_json(api_url, "GET", f"/ingest/{job_id}")
        if status != 200:
            return status, payload
        job_status = payload.get("status")
        if job_status in ("done", "error"):
            return (200 if job_status == "done" else 500), payload
        if time.monotonic() >= deadline:
            return 408, {
                "error": f"Timed out waiting for ingest job {job_id}",
                "last_state": payload,
            }
        time.sleep(interval_s)


def _run_uv_command(home: Path | None, cmd: list[str]) -> tuple[int, dict[str, Any]]:
    if home is None:
        return 1, {
            "error": "Could not locate Learngram repository (LEARNGRAM_HOME).",
            "hint": "Set LEARNGRAM_HOME=/path/to/learngram or run scripts/install_skill.py from the repo.",
        }
    try:
        proc = subprocess.run(
            ["uv", "run", *cmd],
            cwd=str(home),
            capture_output=True,
            text=True,
            check=False,
        )
    except FileNotFoundError:
        return 1, {
            "error": "`uv` executable not found in PATH.",
            "hint": "Install uv (https://docs.astral.sh/uv/) to run local Learngram pipeline jobs.",
        }

    stdout = proc.stdout.strip()
    stderr = proc.stderr.strip()
    parsed: Any = None
    if stdout:
        try:
            parsed = json.loads(stdout)
        except json.JSONDecodeError:
            parsed = None

    result: dict[str, Any] = {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "home": str(home),
    }
    if parsed is not None:
        result["data"] = parsed
    else:
        result["stdout"] = stdout
    if stderr:
        result["stderr"] = stderr
    return (0 if proc.returncode == 0 else 1), result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="learngram_skill",
        description="JSON CLI bridge for the Learngram Agent Skill.",
    )
    parser.add_argument("--api-url", default=None, help="Override LEARNGRAM_API_URL")
    parser.add_argument("--home", default=None, help="Override LEARNGRAM_HOME repo path")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("health", help="Check API and DB health")

    p_search = sub.add_parser("search", help="Search concepts and cards")
    p_search.add_argument("query")
    p_search.add_argument("--topic", default=None)
    p_search.add_argument("--mode", choices=["lexical", "hybrid"], default="lexical")
    p_search.add_argument("--limit", type=int, default=10)

    p_concept = sub.add_parser("concept", help="Get concept details, neighbors, cards, and sources")
    p_concept.add_argument("slug")

    p_feed = sub.add_parser("feed", help="Fetch ranked, recent, random, or saved feed cards")
    p_feed.add_argument("--topic", default=None)
    p_feed.add_argument("--persona", default=None)
    p_feed.add_argument("--sort", choices=["ranked", "recent", "random"], default="ranked")
    p_feed.add_argument("--saved", action="store_true")
    p_feed.add_argument("--limit", type=int, default=10)
    p_feed.add_argument("--offset", type=int, default=0)

    sub.add_parser("topics", help="List topics with card and node counts")
    sub.add_parser("personas", help="List personas with post counts")
    sub.add_parser("stats", help="Fetch learning progress stats and feedback summary")

    p_quiz = sub.add_parser("quiz-pick", help="Select due concepts with grounding chunks for active-recall quizzing")
    p_quiz.add_argument("--topic", default=None)
    p_quiz.add_argument("--limit", type=int, default=3)

    p_url = sub.add_parser("ingest-url", help="Ingest a web article URL")
    p_url.add_argument("url")
    p_url.add_argument("--wait", action="store_true", help="Poll until job completes")
    p_url.add_argument("--timeout", type=float, default=300.0)

    p_file = sub.add_parser("ingest-file", help="Upload and ingest a local document")
    p_file.add_argument("path")
    p_file.add_argument("--wait", action="store_true", help="Poll until job completes")
    p_file.add_argument("--timeout", type=float, default=300.0)

    p_job = sub.add_parser("job-status", help="Check ingest job status (or list recent jobs)")
    p_job.add_argument("job_id", nargs="?", default=None)

    p_fb = sub.add_parser("feedback", help="Submit thumbs up/down feedback on a card")
    p_fb.add_argument("card_id")
    p_fb.add_argument("rating", choices=["up", "down"])
    p_fb.add_argument("--comment", default=None)

    p_save = sub.add_parser("save", help="Toggle bookmark on a card")
    p_save.add_argument("card_id")

    p_int = sub.add_parser("interact", help="Log a learning interaction event")
    p_int.add_argument("node_id")
    p_int.add_argument("event_type", choices=["view", "linger", "save", "not_interested", "go_deeper"])
    p_int.add_argument("--card-id", default=None)
    p_int.add_argument("--dwell-ms", type=int, default=None)

    p_eval = sub.add_parser("eval", help="Run eval-cards quality, calibration, and graph audit")
    p_eval.add_argument("--check", action="store_true", help="Fail non-zero if thresholds are violated")

    p_tune = sub.add_parser("tune", help="Run tune-analogies RLHF loop (dry-run by default)")
    p_tune.add_argument("--apply", action="store_true", help="Write tuned lessons to analogy_system.md")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    api_url = resolve_api_url(args.api_url)

    if args.command == "health":
        status, payload = _request_json(api_url, "GET", "/health")
        if status == 200 and isinstance(payload, dict):
            return _emit({"ok": bool(payload.get("db")), "api_url": api_url, **payload}, 0)
        return _emit({"ok": False, "api_url": api_url, "hint": STARTUP_HINT, **(payload if isinstance(payload, dict) else {"detail": payload})}, 1)

    if args.command == "search":
        status, payload = _request_json(
            api_url,
            "GET",
            "/search",
            params={"q": args.query, "topic": args.topic, "mode": args.mode, "limit": args.limit},
        )
        return _emit(payload, 0 if status == 200 else 1)

    if args.command == "concept":
        encoded = urllib.parse.quote(args.slug, safe="")
        status, payload = _request_json(api_url, "GET", f"/nodes/{encoded}")
        return _emit(payload, 0 if status == 200 else 1)

    if args.command == "feed":
        params: dict[str, Any] = {
            "topic": args.topic,
            "persona": args.persona,
            "sort": args.sort,
            "limit": args.limit,
            "offset": args.offset,
        }
        if args.saved:
            params["saved"] = "true"
        status, payload = _request_json(api_url, "GET", "/feed", params=params)
        return _emit(payload, 0 if status == 200 else 1)

    if args.command == "topics":
        status, payload = _request_json(api_url, "GET", "/topics")
        return _emit(payload, 0 if status == 200 else 1)

    if args.command == "personas":
        status, payload = _request_json(api_url, "GET", "/personas")
        return _emit(payload, 0 if status == 200 else 1)

    if args.command == "stats":
        st_status, st_payload = _request_json(api_url, "GET", "/stats")
        if st_status != 200:
            return _emit(st_payload, 1)
        fb_status, fb_payload = _request_json(api_url, "GET", "/feedback/summary")
        return _emit(
            {
                "stats": st_payload,
                "feedback_summary": fb_payload if fb_status == 200 else None,
            },
            0,
        )

    if args.command == "quiz-pick":
        status, payload = _request_json(
            api_url,
            "GET",
            "/quiz/next",
            params={"topic": args.topic, "limit": args.limit},
        )
        return _emit(payload, 0 if status == 200 else 1)

    if args.command == "ingest-url":
        status, payload = _request_json(api_url, "POST", "/ingest/url", body={"url": args.url})
        if status not in (200, 201, 202):
            return _emit(payload, 1)
        if args.wait and isinstance(payload, dict) and payload.get("id"):
            p_status, p_payload = _poll_job(api_url, str(payload["id"]), timeout_s=args.timeout)
            return _emit(p_payload, 0 if p_status == 200 else 1)
        return _emit(payload, 0)

    if args.command == "ingest-file":
        fpath = Path(args.path).expanduser().resolve()
        if not fpath.is_file():
            return _emit({"error": f"File not found: {fpath}"}, 1)
        status, payload = _upload_file(api_url, fpath)
        if status not in (200, 201, 202):
            return _emit(payload, 1)
        if args.wait and isinstance(payload, dict) and payload.get("id"):
            p_status, p_payload = _poll_job(api_url, str(payload["id"]), timeout_s=args.timeout)
            return _emit(p_payload, 0 if p_status == 200 else 1)
        return _emit(payload, 0)

    if args.command == "job-status":
        path = f"/ingest/{urllib.parse.quote(args.job_id, safe='')}" if args.job_id else "/ingest"
        status, payload = _request_json(api_url, "GET", path)
        return _emit(payload, 0 if status == 200 else 1)

    if args.command == "feedback":
        body: dict[str, Any] = {"card_id": args.card_id, "rating": args.rating}
        if args.comment:
            body["comment"] = args.comment
        status, payload = _request_json(api_url, "POST", "/feedback", body=body)
        return _emit(payload, 0 if status in (200, 201) else 1)

    if args.command == "save":
        encoded = urllib.parse.quote(args.card_id, safe="")
        status, payload = _request_json(api_url, "POST", f"/cards/{encoded}/save")
        return _emit(payload, 0 if status in (200, 201) else 1)

    if args.command == "interact":
        body = {"node_id": args.node_id, "event_type": args.event_type}
        if args.card_id:
            body["card_id"] = args.card_id
        if args.dwell_ms is not None:
            body["dwell_ms"] = args.dwell_ms
        status, payload = _request_json(api_url, "POST", "/interactions", body=body)
        return _emit(payload, 0 if status in (200, 201) else 1)

    if args.command == "eval":
        home = resolve_home(args.home)
        cmd = ["eval-cards", "--json"]
        if args.check:
            cmd.append("--check")
        code, result = _run_uv_command(home, cmd)
        return _emit(result, code)

    if args.command == "tune":
        home = resolve_home(args.home)
        cmd = ["tune-analogies"]
        if not args.apply:
            cmd.append("--dry-run")
        code, result = _run_uv_command(home, cmd)
        return _emit(result, code)

    return _emit({"error": f"Unknown command: {args.command}"}, 1)


if __name__ == "__main__":
    raise SystemExit(main())
