# Sample Learngram Skill Sessions

## Example 1: Ingest an Engineering Blog Post
**User:** "Add this Cloudflare blog post to my learngram: https://blog.cloudflare.com/some-post"

1. Preflight: `python learngram_skill.py health`
2. Ingest: `python learngram_skill.py ingest-url "https://blog.cloudflare.com/some-post" --wait`
3. Report: summarize `nodes_added` and `cards_added`, then offer to explore the top newly added concept.

## Example 2: Rabbit-Hole Concept Exploration
**User:** "Walk me through consistent hashing from my learngram and what I should read next."

1. Preflight: `python learngram_skill.py health`
2. Lookup: `python learngram_skill.py concept consistent-hashing` (or `search "consistent hashing"` if slug is unknown)
3. Present: grounded summary from `cards` + `sources`, list `prerequisites` and `next_concepts`.
4. Log: `python learngram_skill.py interact <node_id> go_deeper`

## Example 3: Source-Grounded Active-Recall Quiz
**User:** "Quiz me on distributed systems."

1. Preflight: `python learngram_skill.py health`
2. Pick: `python learngram_skill.py quiz-pick --topic distributed-systems --limit 2`
3. Ask: 1 sharp question based on `cards` / `grounding_chunks` (without revealing the answer).
4. Grade: compare the user's reply against `grounding_chunks`, cite `document_title`, log `interact <node_id> go_deeper`, and offer the next concept.

## Example 4: Audit & RLHF Tuning
**User:** "Check if my cards have any quality issues and tune my analogy prompt."

1. Audit: `python learngram_skill.py eval` -> summarize rule violations, judge-vs-human precision, and orphan nodes.
2. Preview tune: `python learngram_skill.py tune` (dry-run) -> show proposed lessons and ask before running `tune --apply`.
