# Learngram Skill Workflows

Load this playbook when executing multi-step Learngram workflows.

## Search and Rabbit Hole

1. Run `search "<query>" --mode hybrid` (falls back cleanly to lexical if embeddings are offline).
2. If matching `nodes` are found, pick the most relevant `slug` and run `concept <slug>`.
3. Present a structured, grounded explanation:
   - Core definition from `node.short_description` and the highest-quality `cards`.
   - Cite the linked `sources` (`title`, `source_url`).
   - Show **Prerequisites** (if the user wants foundation) and **Go Deeper** (`next_concepts`) as clickable/named next steps.
4. Log `interact <node.id> go_deeper` so Learngram's feed ranking and `/stats` mastery reflect the exploration.
5. If no matching node exists, tell the user explicitly that the concept is not in their graph yet and offer to ingest a URL or local document.

## Feed and Bookmarks

- **Daily review / study feed**: run `feed --sort ranked --limit 5` (or filter with `--topic` / `--persona`).
- **Saved reading list**: run `feed --saved --limit 10`.
- **Bookmark toggle**: run `save <card_id>` when the user asks to save or unsave a card.
- Always surface the persona voice (`persona_handle`) and `node_slug` so the user can jump straight into a concept rabbit hole.

## Ingesting New Material

- **Web article / blog post**:
  ```bash
  python learngram_skill.py ingest-url "https://example.com/article" --wait
  ```
- **Local file** (`.md`, `.txt`, `.pdf`, `.docx`, `.pptx`, `.html`):
  ```bash
  python learngram_skill.py ingest-file "/path/to/notes.pdf" --wait
  ```
- Report `nodes_added`, `cards_added`, and `status`. If the user wants to inspect what landed, immediately run `search` or `feed --sort recent --limit 5`.
- Note: `POST /ingest/url` rejects private/localhost URLs (SSRF guard) and `POST /ingest` caps uploads at 25 MB.

## Stats and Feedback

- Run `stats` to show:
  - Concepts explored vs total (`explored_nodes / total_nodes`)
  - Saved cards and overall RLHF approval rate
  - Top/weakest topics by mastery and quality score
  - Persona approval breakdown and recent feedback notes
- When the user likes or dislikes a card in chat, record it with:
  ```bash
  python learngram_skill.py feedback <card_id> <up|down> --comment "optional reason"
  ```

## Quality Audit and RLHF Tuning

1. **Audit**: run `eval` (or `eval --check` for strict gate pass/fail). Summarize:
   - Deterministic rule-compliance violations (em-dashes, banned phrases, meme correction check)
   - Judge-vs-human calibration (`precision@0.6`, false positives where judge scored high but user downvoted)
   - Graph health (orphan nodes, grounding coverage)
2. **RLHF Tune**: ALWAYS preview first:
   ```bash
   python learngram_skill.py tune
   ```
   Show the user the proposed style lessons. Only run `tune --apply` after they explicitly confirm.
