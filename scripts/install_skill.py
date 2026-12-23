#!/usr/bin/env python3
"""Cross-agent installer for the Learngram Agent Skill and MCP server configs.

Installs `.agents/skills/learngram/` into global skill directories for:
  - antigravity : ~/.gemini/config/skills/learngram
  - claude      : ~/.claude/skills/learngram
  - codex       : ~/.codex/skills/learngram
  - cursor      : ~/.cursor/skills/learngram

Also writes `~/.learngram-skill.json` with `learngram_home` and `api_url` so the
skill works from any workspace on your machine, and prints ready-to-paste MCP
server configurations for each agent.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_SRC = REPO_ROOT / ".agents" / "skills" / "learngram"
MCP_SERVER_SCRIPT = REPO_ROOT / "services" / "mcp" / "src" / "learngram_mcp" / "server.py"
CONFIG_FILE = Path.home() / ".learngram-skill.json"

AGENT_SKILL_DIRS: dict[str, Path] = {
    "antigravity": Path.home() / ".gemini" / "config" / "skills" / "learngram",
    "claude": Path.home() / ".claude" / "skills" / "learngram",
    "codex": Path.home() / ".codex" / "skills" / "learngram",
    "cursor": Path.home() / ".cursor" / "skills" / "learngram",
}


def build_mcp_configs(api_url: str, repo_root: Path = REPO_ROOT) -> dict[str, dict]:
    server_script = str((repo_root / "services" / "mcp" / "src" / "learngram_mcp" / "server.py").resolve())
    python_exe = sys.executable or "python"
    env = {
        "LEARNGRAM_API_URL": api_url,
        "LEARNGRAM_HOME": str(repo_root.resolve()),
    }
    stdio_entry = {
        "command": python_exe,
        "args": [server_script],
        "env": env,
    }
    return {
        "antigravity_and_cursor_and_claude_json": {
            "mcpServers": {
                "learngram": stdio_entry,
            }
        },
        "codex_config_toml": (
            "[mcp_servers.learngram]\n"
            f'command = {json.dumps(python_exe)}\n'
            f'args = [{json.dumps(server_script)}]\n'
            "[mcp_servers.learngram.env]\n"
            f'LEARNGRAM_API_URL = {json.dumps(api_url)}\n'
            f'LEARNGRAM_HOME = {json.dumps(str(repo_root.resolve()))}\n'
        ),
    }


def install_for_agents(
    agents: list[str],
    *,
    api_url: str = "http://localhost:8000",
    dry_run: bool = False,
    skill_src: Path = SKILL_SRC,
    config_file: Path = CONFIG_FILE,
    agent_dirs: dict[str, Path] | None = None,
) -> dict[str, str]:
    targets = agent_dirs or AGENT_SKILL_DIRS
    if not skill_src.is_dir():
        raise FileNotFoundError(f"Skill source directory not found: {skill_src}")

    results: dict[str, str] = {}
    for agent in agents:
        dest = targets[agent]
        if dry_run:
            results[agent] = f"would copy {skill_src} -> {dest}"
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_symlink() or dest.is_file():
            dest.unlink()
        elif dest.is_dir():
            shutil.rmtree(dest)
        shutil.copytree(skill_src, dest)
        results[agent] = str(dest)

    if not dry_run:
        config_payload = {
            "api_url": api_url.rstrip("/"),
            "learngram_home": str(REPO_ROOT.resolve()),
        }
        config_file.write_text(json.dumps(config_payload, indent=2) + "\n", encoding="utf-8")

    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Install the Learngram Agent Skill across AI coding agents.")
    parser.add_argument(
        "--agents",
        nargs="+",
        choices=[*AGENT_SKILL_DIRS.keys(), "all"],
        default=["all"],
        help="Target agents to install into (default: all).",
    )
    parser.add_argument(
        "--api-url",
        default="http://localhost:8000",
        help="Default Learngram API URL stored in ~/.learngram-skill.json.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Show what would be installed without writing.")
    parser.add_argument(
        "--print-mcp-config",
        action="store_true",
        help="Print ready-to-paste MCP server configs for Antigravity, Claude Code, Cursor, and Codex.",
    )
    args = parser.parse_args(argv)

    selected = list(AGENT_SKILL_DIRS.keys()) if "all" in args.agents else args.agents
    installed = install_for_agents(selected, api_url=args.api_url, dry_run=args.dry_run)

    output: dict = {
        "dry_run": args.dry_run,
        "config_file": str(CONFIG_FILE),
        "installed": installed,
    }
    if args.print_mcp_config:
        output["mcp_configs"] = build_mcp_configs(args.api_url)

    print(json.dumps(output, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
