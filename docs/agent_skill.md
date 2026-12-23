# Learngram Agent Skill & MCP Server

Learngram ships as both a portable **Agent Skill** (`.agents/skills/learngram/`) and a zero-dependency **MCP stdio server** (`services/mcp/`), so you can ingest resources, explore your knowledge graph, run grounded active-recall quizzes, and audit/tune cards from **any** AI coding agent.

## Quick Install (All Agents)

From the `learngram` repo root:

```bash
python scripts/install_skill.py --agents all --print-mcp-config
```

This copies `.agents/skills/learngram/` into:
- **Antigravity**: `~/.gemini/config/skills/learngram`
- **Claude Code**: `~/.claude/skills/learngram`
- **Codex**: `~/.codex/skills/learngram`
- **Cursor**: `~/.cursor/skills/learngram`

And writes `~/.learngram-skill.json` with your `LEARNGRAM_HOME` and `LEARNGRAM_API_URL`, so the skill works from any workspace on your machine.

To preview without writing:

```bash
python scripts/install_skill.py --agents all --dry-run
```

## Optional: Native MCP Tools (`learngram-mcp`)

The MCP server (`services/mcp/src/learngram_mcp/server.py`) uses only Python's standard library and exposes 12 native tools:

- `learngram_health`
- `learngram_search`
- `learngram_concept`
- `learngram_feed`
- `learngram_stats`
- `learngram_quiz_next`
- `learngram_ingest_url`
- `learngram_ingest_file`
- `learngram_feedback`
- `learngram_save_card`
- `learngram_log_interaction`
- `learngram_eval`

Run `python scripts/install_skill.py --dry-run --print-mcp-config` to get copy-paste snippets for:
- **Antigravity** (`~/.gemini/config/mcp_config.json`)
- **Claude Code** (`.mcp.json` or `claude mcp add`)
- **Cursor** (`.cursor/mcp.json`)
- **Codex** (`~/.codex/config.toml`)

## Example Prompts Once Installed

- *"Ingest https://martinfowler.com/articles/patterns-of-distributed-systems/ into my learngram"*
- *"Teach me consistent hashing from my learngram and show what I should read next"*
- *"Quiz me on distributed systems from my saved cards"*
- *"Check my learngram learning stats and run eval-cards to see if any cards violate rules"*
- *"Preview tune-analogies from my feedback votes"*
