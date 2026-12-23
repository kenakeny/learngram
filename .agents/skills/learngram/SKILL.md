---
name: learngram
description: >-
  Connects the agent to the user's personal Learngram knowledge graph, RAG-grounded
  study cards, and active-recall tutor. Use when the user asks to ingest a URL,
  file, or notes into Learngram; search or explore a concept and its prerequisites
  ("rabbit hole"); get quizzed or review saved concepts from their knowledge graph;
  check learning stats; submit card feedback; audit card quality (eval-cards); or
  tune analogy prompts from RLHF votes.
---

# Learngram Agent Skill

Use this skill to interact with the user's Learngram knowledge graph, RAG-grounded cards, and active-recall tutor. Every answer taught or graded through this skill must stay grounded in the user's actual sources and cards—never generic AI filler.

All operations run through the stdlib-only JSON helper [learngram_skill.py](./scripts/learngram_skill.py) (or the equivalent `learngram-mcp` tools if the MCP server is enabled in the host agent).

## Step 0: Preflight Check

Before running any live query or ingestion, verify the Learngram API is reachable:

```bash
python .agents/skills/learngram/scripts/learngram_skill.py health
```

(When installed globally, invoke `learngram_skill.py` using this skill's directory path.)

- If `ok` is `true` and `db` is `true`, proceed.
- If the API is unreachable or degraded, **stop and report the exact startup commands** from [api_and_env.md](./references/api_and_env.md) instead of fabricating knowledge-graph results.

## Intent Router

Pick the workflow that matches the user's request and load the linked reference only if you need the full playbook:

| User Intent | Command | Reference |
|---|---|---|
| Search concepts or cards | `learngram_skill.py search "<query>" [--topic T] [--mode lexical\|hybrid]` | [workflows.md](./references/workflows.md#search-and-rabbit-hole) |
| Explore a concept / prerequisites / go deeper | `learngram_skill.py concept <slug>` | [workflows.md](./references/workflows.md#search-and-rabbit-hole) |
| Browse feed / saved cards / persona takes | `learngram_skill.py feed [--topic T] [--persona P] [--saved] [--sort ranked\|recent\|random]` | [workflows.md](./references/workflows.md#feed-and-bookmarks) |
| Active-recall quiz / review due concepts | `learngram_skill.py quiz-pick [--topic T] [--limit 3]` | [quiz_rubric.md](./references/quiz_rubric.md) |
| Ingest a URL or local file | `learngram_skill.py ingest-url "<url>" --wait` or `ingest-file "<path>" --wait` | [workflows.md](./references/workflows.md#ingesting-new-material) |
| Check learning progress & feedback stats | `learngram_skill.py stats` | [workflows.md](./references/workflows.md#stats-and-feedback) |
| Bookmark a card or log learning event | `learngram_skill.py save <card_id>` / `interact <node_id> <event_type>` | [workflows.md](./references/workflows.md#feed-and-bookmarks) |
| Record thumbs up/down feedback | `learngram_skill.py feedback <card_id> <up\|down> [--comment "..."]` | [workflows.md](./references/workflows.md#stats-and-feedback) |
| Audit card quality & judge calibration | `learngram_skill.py eval [--check]` | [workflows.md](./references/workflows.md#quality-audit-and-rlhf-tuning) |
| Preview / apply RLHF prompt tuning | `learngram_skill.py tune` (dry-run by default; `--apply` only after user confirmation) | [workflows.md](./references/workflows.md#quality-audit-and-rlhf-tuning) |

## Non-Negotiable Guardrails

1. **Ground every explanation and quiz grade in retrieved data.** Cite the returned `cards` and `sources` / `grounding_chunks`. If a concept is not in the user's graph, say so explicitly and offer to ingest a doc or URL for it.
2. **Never silently overwrite prompts.** Always run `learngram_skill.py tune` in dry-run mode first, show the proposed lessons to the user, and only pass `--apply` after explicit confirmation.
3. **Log learning interactions cleanly.** When the user explores a concept or completes a quiz question, record `interact <node_id> go_deeper` (or `view`) so feed ranking and future `quiz-pick` scheduling stay accurate.
4. **Respect Learngram's voice rules.** When summarizing or drafting card improvements, avoid em-dashes and generic filler phrases (matching `generation_rules.md`).
5. **Fail loudly on missing config.** Never guess `LEARNGRAM_API_URL` or `LEARNGRAM_HOME` silently; rely on the CLI's structured error JSON and show the user the fix.

## Additional Resources

- Detailed workflow playbooks: [workflows.md](./references/workflows.md)
- Active-recall tutoring & grading rubric: [quiz_rubric.md](./references/quiz_rubric.md)
- Environment variables, API endpoints & startup runbook: [api_and_env.md](./references/api_and_env.md)
- Concrete end-to-end session examples: [sample_sessions.md](./examples/sample_sessions.md)
