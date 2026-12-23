# Active-Recall Tutoring & Grading Rubric

Use this rubric whenever the user asks to be quizzed, tested, or reviewed on concepts from Learngram.

## 1. Pick a Concept

Run `quiz-pick [--topic T] [--limit 3]`.
- Pick the top candidate (it prioritizes saved concepts stalest-first, then previously explored concepts, then foundational unexplored concepts).
- Tell the user *why* this concept was selected (`candidate.reason`).

## 2. Ask ONE Focused Question

Choose the sharpest question format supported by the returned payload:
- **Spot-the-bug (preferred when a `meme` card is present)**: Show the wrong claim from Devon's meme post (hiding the correction!) and ask the user to identify what is wrong and fix it.
- **Mechanism / Tradeoff check**: Ask a concise conceptual question answerable directly from `grounding_chunks` and `cards` (e.g., *"In Raft, what prevents two candidates from both winning leader election in the same term?"*).
- **Prerequisite bridge**: If `prerequisites` are listed, ask how the concept builds on or differs from one of its prerequisites.

Keep the prompt to 1–3 sentences. Do not dump the answer or hints prematurely.

## 3. Grade Strictly Against Grounding Chunks

When the user replies:
1. Check their answer strictly against `grounding_chunks` and `cards`—do not invent facts outside the retrieved context.
2. Give a clear verdict: **Solid**, **Partially right**, or **Missed it**, followed by a 2–3 sentence explanation citing the `document_title` (and `source_url` if present).
3. Record the session by running `interact <node.id> go_deeper` (or `view`).
4. Offer a crisp next move:
   - Walk deeper (`concept <slug>` to see `next_concepts`),
   - Try the next due quiz concept, or
   - Save the best card (`save <card_id>`).
