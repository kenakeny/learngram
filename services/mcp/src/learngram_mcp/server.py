#!/usr/bin/env python3
"""Stdlib-only MCP (Model Context Protocol) stdio server for Learngram.

Speaks JSON-RPC 2.0 over newline-delimited stdio (MCP protocol 2024-11-05)
with zero third-party dependencies so it runs in Antigravity, Claude Code,
Codex, Cursor, and Claude Desktop using either `uv run learngram-mcp` or
plain `python services/mcp/src/learngram_mcp/server.py`.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import urllib.parse
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "learngram-mcp", "version": "0.1.0"}


def _load_skill_module():
    """Load the shared stdlib skill helper without requiring extra PYTHONPATH."""
    repo_root = Path(__file__).resolve().parents[4]
    skill_path = repo_root / ".agents" / "skills" / "learngram" / "scripts" / "learngram_skill.py"
    spec = importlib.util.spec_from_file_location("learngram_skill_cli", skill_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load learngram_skill.py at {skill_path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_SKILL = _load_skill_module()

TOOLS: list[dict[str, Any]] = [
    {
        "name": "learngram_health",
        "description": "Check if the Learngram API and Postgres database are reachable.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "learngram_search",
        "description": "Search the user's Learngram knowledge graph and grounded cards (lexical or hybrid RRF).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Search query."},
                "topic": {"type": "string", "description": "Optional topic filter."},
                "mode": {"type": "string", "enum": ["lexical", "hybrid"], "default": "lexical"},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
    },
    {
        "name": "learngram_concept",
        "description": "Fetch full concept details, prerequisites, deeper concepts, related nodes, cards, and sources.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "slug": {"type": "string", "description": "Concept slug or UUID."},
            },
            "required": ["slug"],
            "additionalProperties": False,
        },
    },
    {
        "name": "learngram_feed",
        "description": "Fetch ranked, recent, random, or saved Learngram study cards.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string"},
                "persona": {"type": "string"},
                "sort": {"type": "string", "enum": ["ranked", "recent", "random"], "default": "ranked"},
                "saved": {"type": "boolean", "default": False},
                "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10},
                "offset": {"type": "integer", "minimum": 0, "default": 0},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "learngram_stats",
        "description": "Get learning progress stats, topic mastery, persona approval rates, and recent feedback comments.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "learngram_quiz_next",
        "description": "Pick due or unexplored concepts with cards, prerequisites, and source chunks for grounded active-recall quizzing.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "topic": {"type": "string", "description": "Optional topic filter."},
                "limit": {"type": "integer", "minimum": 1, "maximum": 10, "default": 3},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "learngram_ingest_url",
        "description": "Ingest a web article URL into Learngram (SSRF-guarded) and optionally wait for pipeline completion.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "Public http(s) URL to ingest."},
                "wait": {"type": "boolean", "default": True},
            },
            "required": ["url"],
            "additionalProperties": False,
        },
    },
    {
        "name": "learngram_ingest_file",
        "description": "Upload and ingest a local document (.md, .txt, .pdf, .docx, .pptx, .html) into Learngram.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Local path to file."},
                "wait": {"type": "boolean", "default": True},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "learngram_feedback",
        "description": "Submit thumbs up/down RLHF feedback on a Learngram card.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "card_id": {"type": "string"},
                "rating": {"type": "string", "enum": ["up", "down"]},
                "comment": {"type": "string"},
            },
            "required": ["card_id", "rating"],
            "additionalProperties": False,
        },
    },
    {
        "name": "learngram_save_card",
        "description": "Toggle bookmark/save status on a Learngram card.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "card_id": {"type": "string"},
            },
            "required": ["card_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "learngram_log_interaction",
        "description": "Record a learning interaction (view, linger, save, not_interested, go_deeper) for a node.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "node_id": {"type": "string"},
                "event_type": {
                    "type": "string",
                    "enum": ["view", "linger", "save", "not_interested", "go_deeper"],
                },
                "card_id": {"type": "string"},
                "dwell_ms": {"type": "integer", "minimum": 0},
            },
            "required": ["node_id", "event_type"],
            "additionalProperties": False,
        },
    },
    {
        "name": "learngram_eval",
        "description": "Run eval-cards quality, rule-compliance, judge-vs-human calibration, and graph health audit.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "check": {"type": "boolean", "default": False},
            },
            "additionalProperties": False,
        },
    },
]


def dispatch_tool(name: str, arguments: dict[str, Any] | None = None) -> tuple[bool, Any]:
    """Execute a tool call and return (is_error, payload)."""
    args = arguments or {}
    api_url = _SKILL.resolve_api_url()

    if name == "learngram_health":
        status, payload = _SKILL._request_json(api_url, "GET", "/health")
        if status == 200 and isinstance(payload, dict):
            return False, {"ok": bool(payload.get("db")), "api_url": api_url, **payload}
        return True, {"ok": False, "api_url": api_url, "hint": _SKILL.STARTUP_HINT, **(payload if isinstance(payload, dict) else {"detail": payload})}

    if name == "learngram_search":
        status, payload = _SKILL._request_json(
            api_url,
            "GET",
            "/search",
            params={
                "q": args["query"],
                "topic": args.get("topic"),
                "mode": args.get("mode", "lexical"),
                "limit": args.get("limit", 10),
            },
        )
        return (status != 200), payload

    if name == "learngram_concept":
        encoded = urllib.parse.quote(str(args["slug"]), safe="")
        status, payload = _SKILL._request_json(api_url, "GET", f"/nodes/{encoded}")
        return (status != 200), payload

    if name == "learngram_feed":
        params: dict[str, Any] = {
            "topic": args.get("topic"),
            "persona": args.get("persona"),
            "sort": args.get("sort", "ranked"),
            "limit": args.get("limit", 10),
            "offset": args.get("offset", 0),
        }
        if args.get("saved"):
            params["saved"] = "true"
        status, payload = _SKILL._request_json(api_url, "GET", "/feed", params=params)
        return (status != 200), payload

    if name == "learngram_stats":
        st_status, st_payload = _SKILL._request_json(api_url, "GET", "/stats")
        if st_status != 200:
            return True, st_payload
        fb_status, fb_payload = _SKILL._request_json(api_url, "GET", "/feedback/summary")
        return False, {"stats": st_payload, "feedback_summary": fb_payload if fb_status == 200 else None}

    if name == "learngram_quiz_next":
        status, payload = _SKILL._request_json(
            api_url,
            "GET",
            "/quiz/next",
            params={"topic": args.get("topic"), "limit": args.get("limit", 3)},
        )
        return (status != 200), payload

    if name == "learngram_ingest_url":
        status, payload = _SKILL._request_json(api_url, "POST", "/ingest/url", body={"url": args["url"]})
        if status not in (200, 201, 202):
            return True, payload
        if args.get("wait", True) and isinstance(payload, dict) and payload.get("id"):
            p_status, p_payload = _SKILL._poll_job(api_url, str(payload["id"]))
            return (p_status != 200), p_payload
        return False, payload

    if name == "learngram_ingest_file":
        fpath = Path(str(args["path"])).expanduser().resolve()
        if not fpath.is_file():
            return True, {"error": f"File not found: {fpath}"}
        status, payload = _SKILL._upload_file(api_url, fpath)
        if status not in (200, 201, 202):
            return True, payload
        if args.get("wait", True) and isinstance(payload, dict) and payload.get("id"):
            p_status, p_payload = _SKILL._poll_job(api_url, str(payload["id"]))
            return (p_status != 200), p_payload
        return False, payload

    if name == "learngram_feedback":
        body: dict[str, Any] = {"card_id": args["card_id"], "rating": args["rating"]}
        if args.get("comment"):
            body["comment"] = args["comment"]
        status, payload = _SKILL._request_json(api_url, "POST", "/feedback", body=body)
        return (status not in (200, 201)), payload

    if name == "learngram_save_card":
        encoded = urllib.parse.quote(str(args["card_id"]), safe="")
        status, payload = _SKILL._request_json(api_url, "POST", f"/cards/{encoded}/save")
        return (status not in (200, 201)), payload

    if name == "learngram_log_interaction":
        body = {"node_id": args["node_id"], "event_type": args["event_type"]}
        if args.get("card_id"):
            body["card_id"] = args["card_id"]
        if args.get("dwell_ms") is not None:
            body["dwell_ms"] = args["dwell_ms"]
        status, payload = _SKILL._request_json(api_url, "POST", "/interactions", body=body)
        return (status not in (200, 201)), payload

    if name == "learngram_eval":
        home = _SKILL.resolve_home()
        cmd = ["eval-cards", "--json"]
        if args.get("check"):
            cmd.append("--check")
        code, result = _SKILL._run_uv_command(home, cmd)
        return (code != 0), result

    return True, {"error": f"Unknown tool: {name}"}


def handle_message(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Process one JSON-RPC 2.0 request and return a response dict (or None for notifications)."""
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "notifications/initialized" or msg_id is None:
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        tool_args = params.get("arguments") or {}
        try:
            is_error, payload = dispatch_tool(tool_name, tool_args)
        except Exception as exc:  # noqa: BLE001
            is_error, payload = True, {"error": str(exc)}
        return {
            "jsonrpc": "2.0",
            "id": msg_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
                "isError": is_error,
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": msg_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        resp = handle_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
