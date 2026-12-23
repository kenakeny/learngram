"""Tests for the Learngram Agent Skill manifest, stdlib JSON CLI, MCP server, and installer."""
from __future__ import annotations

import importlib.util
import json
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / ".agents" / "skills" / "learngram"
SKILL_MD = SKILL_DIR / "SKILL.md"
SKILL_CLI_PATH = SKILL_DIR / "scripts" / "learngram_skill.py"
INSTALLER_PATH = REPO_ROOT / "scripts" / "install_skill.py"
MCP_SERVER_PATH = REPO_ROOT / "services" / "mcp" / "src" / "learngram_mcp" / "server.py"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


skill_cli = _load_module("learngram_skill_test", SKILL_CLI_PATH)
installer = _load_module("learngram_installer_test", INSTALLER_PATH)
mcp_server = _load_module("learngram_mcp_test", MCP_SERVER_PATH)


# ---------------------------------------------------------------------------
# 1. SKILL.md manifest & progressive-disclosure checks
# ---------------------------------------------------------------------------
def test_skill_manifest_frontmatter_and_links():
    text = SKILL_MD.read_text(encoding="utf-8")
    lines = text.splitlines()
    assert lines[0] == "---"
    end_idx = lines.index("---", 1)
    frontmatter = "\n".join(lines[1:end_idx])
    assert "name: learngram" in frontmatter
    assert "description:" in frontmatter
    # Progressive disclosure budget: keep SKILL.md concise
    assert len(lines) <= 180

    # Every relative markdown link in SKILL.md must resolve to an existing file
    rel_links = re.findall(r"\]\(\./([^)#]+)", text)
    assert len(rel_links) >= 4
    for rel in rel_links:
        target = SKILL_DIR / rel
        assert target.is_file(), f"Broken relative link in SKILL.md: ./{rel}"


# ---------------------------------------------------------------------------
# 2. Stdlib JSON CLI tests
# ---------------------------------------------------------------------------
def test_skill_cli_health_ok_and_unreachable(monkeypatch, capsys):
    monkeypatch.setattr(skill_cli, "_request_json", lambda *a, **kw: (200, {"status": "ok", "db": True}))
    rc = skill_cli.main(["health"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["ok"] is True
    assert out["db"] is True

    monkeypatch.setattr(
        skill_cli,
        "_request_json",
        lambda *a, **kw: (0, {"error": "Cannot reach Learngram API", "hint": skill_cli.STARTUP_HINT}),
    )
    rc_err = skill_cli.main(["health"])
    assert rc_err == 1
    out_err = json.loads(capsys.readouterr().out)
    assert out_err["ok"] is False
    assert "hint" in out_err


def test_skill_cli_search_concept_quiz_and_stats(monkeypatch, capsys):
    calls: list[tuple[str, str, dict | None]] = []

    def fake_req(api_url, method, path, *, params=None, body=None, timeout=20.0):
        calls.append((method, path, params))
        if path == "/search":
            return 200, {"query": "raft", "nodes": [{"slug": "raft"}], "cards": []}
        if path == "/nodes/raft":
            return 200, {"node": {"slug": "raft"}, "prerequisites": [], "next_concepts": [], "related": [], "cards": [], "sources": []}
        if path == "/quiz/next":
            return 200, {"items": [{"node": {"slug": "raft"}}], "total_candidates": 1}
        if path == "/stats":
            return 200, {"total_nodes": 10}
        if path == "/feedback/summary":
            return 200, {"total": 4}
        return 404, {"error": "not found"}

    monkeypatch.setattr(skill_cli, "_request_json", fake_req)

    assert skill_cli.main(["search", "raft", "--mode", "hybrid", "--limit", "5"]) == 0
    assert json.loads(capsys.readouterr().out)["nodes"][0]["slug"] == "raft"

    assert skill_cli.main(["concept", "raft"]) == 0
    assert json.loads(capsys.readouterr().out)["node"]["slug"] == "raft"

    assert skill_cli.main(["quiz-pick", "--topic", "distributed-systems", "--limit", "2"]) == 0
    assert json.loads(capsys.readouterr().out)["total_candidates"] == 1

    assert skill_cli.main(["stats"]) == 0
    st = json.loads(capsys.readouterr().out)
    assert st["stats"]["total_nodes"] == 10
    assert st["feedback_summary"]["total"] == 4


def test_skill_cli_multipart_and_tune_defaults_to_dry_run(tmp_path, monkeypatch, capsys):
    sample = tmp_path / "notes.md"
    sample.write_text("# Consensus\nRaft uses leader election.", encoding="utf-8")
    body, content_type = skill_cli._build_multipart("file", sample)
    assert b'filename="notes.md"' in body
    assert b"Raft uses leader election." in body
    assert content_type.startswith("multipart/form-data; boundary=")

    seen_cmds: list[list[str]] = []

    def fake_uv(home, cmd):
        seen_cmds.append(cmd)
        return 0, {"ok": True, "returncode": 0}

    monkeypatch.setattr(skill_cli, "_run_uv_command", fake_uv)
    assert skill_cli.main(["tune"]) == 0
    assert seen_cmds[-1] == ["tune-analogies", "--dry-run"]
    capsys.readouterr()

    assert skill_cli.main(["tune", "--apply"]) == 0
    assert seen_cmds[-1] == ["tune-analogies"]


# ---------------------------------------------------------------------------
# 3. MCP stdio server tests
# ---------------------------------------------------------------------------
def test_mcp_initialize_list_and_call(monkeypatch):
    init_resp = mcp_server.handle_message({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp is not None
    assert init_resp["result"]["serverInfo"]["name"] == "learngram-mcp"

    # Notification returns None
    assert mcp_server.handle_message({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None

    list_resp = mcp_server.handle_message({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    assert list_resp is not None
    tool_names = {t["name"] for t in list_resp["result"]["tools"]}
    assert {"learngram_health", "learngram_search", "learngram_concept", "learngram_quiz_next", "learngram_ingest_url"} <= tool_names

    monkeypatch.setattr(mcp_server._SKILL, "_request_json", lambda *a, **kw: (200, {"items": [], "total_candidates": 0}))
    call_resp = mcp_server.handle_message(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "learngram_quiz_next", "arguments": {"limit": 2}},
        }
    )
    assert call_resp is not None
    assert call_resp["result"]["isError"] is False
    parsed = json.loads(call_resp["result"]["content"][0]["text"])
    assert parsed == {"items": [], "total_candidates": 0}


# ---------------------------------------------------------------------------
# 4. Cross-agent installer tests
# ---------------------------------------------------------------------------
def test_installer_copies_skill_and_writes_config(tmp_path):
    fake_dirs = {
        "antigravity": tmp_path / "gemini" / "skills" / "learngram",
        "claude": tmp_path / "claude" / "skills" / "learngram",
        "codex": tmp_path / "codex" / "skills" / "learngram",
        "cursor": tmp_path / "cursor" / "skills" / "learngram",
    }
    cfg = tmp_path / ".learngram-skill.json"

    installed = installer.install_for_agents(
        list(fake_dirs.keys()),
        api_url="http://localhost:8000/",
        dry_run=False,
        skill_src=SKILL_DIR,
        config_file=cfg,
        agent_dirs=fake_dirs,
    )
    for agent, path_str in installed.items():
        dest = Path(path_str)
        assert (dest / "SKILL.md").is_file(), f"Missing SKILL.md for {agent}"
        assert (dest / "scripts" / "learngram_skill.py").is_file()

    saved_cfg = json.loads(cfg.read_text(encoding="utf-8"))
    assert saved_cfg["api_url"] == "http://localhost:8000"
    assert Path(saved_cfg["learngram_home"]).resolve() == REPO_ROOT.resolve()

    mcp_cfgs = installer.build_mcp_configs("http://localhost:8000")
    assert "learngram" in mcp_cfgs["antigravity_and_cursor_and_claude_json"]["mcpServers"]
    assert "[mcp_servers.learngram]" in mcp_cfgs["codex_config_toml"]
