# Learning & Evaluation Harness

Evaluating a learning feed has two failure modes: trusting vibes ("the cards look good to me") or trusting an LLM judge without checking whether the judge agrees with humans or whether the learner actually remembers anything.

This document specifies Learngram's four-layer evaluation harness. The layers move from cheap, deterministic checks up to actual learning outcomes. Layers 1, 3, and graph/coverage health are implemented in `services/ingestion/src/learngram_ingestion/eval_harness.py` (`uv run eval-cards`); Layer 2 builds on the empirical calibration in `retrieval.py`; Layer 4 defines the learning-retention protocol so we can test whether Learngram beats a dumb baseline.

---

## Running the Harness

From the repository root:

```powershell
# Human-readable audit report against the current database
uv run eval-cards

# Machine-readable JSON (for logging, diffs, or dashboards)
uv run eval-cards --json

# CI / pre-release gate: exits non-zero if rule violations or critical invariants fail
uv run eval-cards --check
```

Unit tests for the pure evaluation functions live in `tests/test_eval.py` and run without a database (`uv run pytest tests/test_eval.py -v`).

---

## Layer 1: Deterministic Style & Rule Gate (Zero-LLM Baseline)

**Question:** Do generated cards obey the hard formatting and voice rules in `prompts/generation_rules.md` before we spend a single token on an LLM judge?

**Why start here:** An LLM judge is expensive, noisy, and bad at noticing punctuation slips. A regex/string gate is free, 100% reproducible, and catches obvious prompt drift immediately.

### Checks

| Check | Rule Source | Pass Condition |
| --- | --- | --- |
| Em-dash & en-dash ban | `generation_rules.md` ("NEVER use em dashes (`—`) or en dashes (`–`)") | Zero occurrences of `\u2014` (`—`) or `\u2013` (`–`) in `hook` or `body` |
| Banned phrases scan | `generation_rules.md` ("Banned phrases") | Case-insensitive zero match against `"It's all about"`, `"Think of it as"`, `"Plus,"`, `"Perfect for"`, `"Future-proofing"`, `"Drastically improves"`, `"Boosting speed"`, `"game-changer"`, `"delve"`, `"In today's world"`, `"At the end of the day"` |
| Length bounds | Feed-sized constraint | Non-empty `hook` and `body`; `oneliner` stays crisp (single-line/short), non-meme posts stay within feed-readable bounds (not truncated stubs, not walls of text) |
| Meme correction invariant | `README.md` + `personas.py` | Every `post_style = 'meme'` card (Devon / `@chatgpt-intern`) contains a non-empty factual correction paired with the joke, so wrong explanations never enter the feed unfixed |

### Reading the Metric

Report **rule violation rate** = `cards_with_any_violation / total_evaluated_cards`, broken down by rule and by persona. Under `--check`, a non-zero em-dash count or a missing meme correction is a hard failure; a spike in banned phrases signals that a prompt edit or model swap regressed voice adherence.

**Limitation:** Passing Layer 1 only proves a card *looks* like it followed the rules. A completely hallucinated fact written in crisp, em-dash-free prose will pass Layer 1 with 100%.

---

## Layer 2: Retrieval & Grounding Eval

**Question:** Are cards grounded in relevant source chunks, and is `rag_max_distance` set in the right place for the active embedding model?

**Method:** Measure retrieval quality directly on `document_chunks` using cosine distance (`dc.embedding <=> query_vec`).

### Core Metrics

1. **Grounding coverage:** Percentage of `nodes` that have at least one card passing `MIN_FEED_QUALITY` (`0.6`), plus the count of nodes skipped because `retrieve_grounding()` returned 0 chunks.
2. **Cosine distance quantiles (`p10`, `p50`, `p90`):** Compare the distance distribution of top-`k` (`k=4`) retrieved chunks for real concept queries against a **dumb random-chunk baseline** (cosine distance between each node query and randomly sampled unrelated chunks).
3. **Threshold sensitivity sweep:** Sweep `rag_max_distance` across `[0.25, 0.30, 0.34, 0.40, 0.45, 0.50, 0.60]` and record:
   - `% of nodes with >= 1 chunk` (recall / coverage)
   - `% of random chunks falsely admitted` (noise / false-grounding rate)
4. **Graph & structural health:** Count orphan nodes (`0` incoming and `0` outgoing edges), check `depth_level` (`1..5`) distribution, and flag documents stuck with `processed_at IS NULL`.

### Provider Calibration Reference (`retrieval.py`)

Different embedding spaces have completely different cosine distance scales, so thresholds are never portable across providers:

| Embedding Provider | Model | Default `rag_max_distance` | Empirical Basis |
| --- | --- | --- | --- |
| `ollama` | `nomic-embed-text` (with `search_query:` / `search_document:` prefixes) | `0.34` | Calibrated on 120 sampled nodes: 4th-best true match `p90 = 0.304` vs. random chunk `p10 = 0.371`; `0.34` sits cleanly in the gap. |
| `gemini` | `text-embedding-004` | `0.50` | Wider cosine distance spread than Nomic; override via `RAG_MAX_DISTANCE` in `.env` after running a local sweep. |

**Guardrail:** Any time you change the embedding model, chunk size, or prefix scheme, re-run `uv run embed --rechunk` and re-verify the distance gap before trusting `rag_max_distance`.

---

## Layer 3: LLM-as-Judge Calibration vs Human RLHF

**Question:** Does the automated faithfulness judge (`cards.quality_score >= 0.6`) actually agree with human thumbs-up / thumbs-down votes (`card_feedback`)?

**Why this matters:** The feed gate trusts `quality_score >= 0.6` to decide what learners see, and the retry-with-feedback loop optimizes against the judge. If the judge is poorly calibrated, the pipeline will silently filter out good cards or wave through bad ones.

### Calibration Metrics

Given joined `(cards.quality_score, card_feedback.rating)` pairs:

1. **Mean score separation:** Compare `mean(quality_score | rating = 'up')` vs. `mean(quality_score | rating = 'down')`. A healthy judge should assign meaningfully higher scores to upvoted cards than downvoted ones.
2. **Precision at threshold (`precision@0.6`):** Among cards the judge passed (`quality_score >= 0.6`) that received human feedback, what fraction were upvoted?
   - `precision@0.6 = count(score >= 0.6 AND rating = 'up') / count(score >= 0.6)`
3. **False-positive rate (high-confidence misses):** Fraction of downvoted cards that the judge scored generously (e.g. `quality_score >= 0.8` but `rating = 'down'`). These are the most informative failure cases — inspect their `card_feedback.comment` notes directly.
4. **Slice breakdowns:** Compute approval rate and mean `quality_score` **per persona** (`@exhausted-senior`, `@10x-engineer`, `@friendly-junior`, `@chatgpt-intern`) and **per topic**. A judge that penalizes dry humor (`rant`) or over-scores verbose explanations (`stackoverflow`) will show up immediately in per-persona slices.

### Avoiding Goodhart's Law

When `quality_score` becomes the target of retry-with-feedback *and* `tune-analogies` rewrites prompts from votes, two failure modes appear:

- **Judge gaming:** The generator learns phrasing that flatters the faithfulness judge (e.g., stiff, textbook-like restatements of the retrieved chunks) while losing readability and human upvotes.
- **Voice overfitting:** `tune-analogies` over-corrects on 3–5 recent downvotes and turns every card into one narrow template.

**Mitigation:** Always inspect **human approval rate** (`GET /stats`, `GET /feedback/summary`) alongside **judge pass rate** and **Layer 1 style compliance**. Never tune prompts or raise `MIN_QUALITY` using judge scores alone.

---

## Layer 4: Learning & Retention Harness

**Question:** Does scrolling Learngram actually help someone learn and retain concepts better than a dumb random feed?

Layers 1–3 measure *content quality*, not *learning*. Layer 4 defines the protocol for measuring actual retention using the existing schema (`nodes`, `edges`, `interactions`) plus lightweight recall checks.

### 1. Active-Recall Micro-Quizzes / Cloze Checks

- For concepts the learner has engaged with (`interactions.event_type IN ('go_deeper', 'save')`), generate or serve a short 1-question cloze or tradeoff check anchored to the same retrieved chunks.
- Store recall outcomes (`correct` / `incorrect`, latency) as interaction events or a dedicated `recall_checks` table, rather than relying on self-reported "I feel like I learned this."

### 2. Spaced-Repetition Intervals via `interactions` Timestamps

- Use `interactions.created_at` per `node_id` to track time since last exposure (`now() - max(created_at)`).
- Schedule re-surfacing at expanding intervals (e.g. **1 day -> 3 days -> 7 days -> 21 days**) for concepts the learner saved or explored, and reset the interval on a missed recall check.
- Track **delayed retention rate** (recall accuracy at `>= 3 days` after first exposure), which separates real learning from short-term recognition.

### 3. Concept-Graph Mastery & Prerequisite Readiness

- Leverage directed `edges` (`relationship_type = 'prerequisite_of'`) to compute **prerequisite readiness**: a concept at `depth_level > 1` is "ready" when its prerequisite nodes have been explored (`go_deeper` or passed a recall check).
- Measure **topic mastery** as `(explored_nodes / total_nodes)` weighted by recall accuracy, rather than raw view count. (Current `/stats` reports `explored_nodes / total_nodes` as the v1 proxy.)

### 4. Comparison Against a Dumb Baseline

Never report a ranked-feed number in isolation. Compare `sort=ranked` (and future spaced-repetition scheduling) against `sort=random` (already supported via `GET /feed?sort=random&seed=...`):

- **Split cleanly:** Assign topics or sessions deterministically by seed (`ranked` vs. `random`) so both arms draw from the same card pool (`quality_score >= 0.6`).
- **Primary outcome:** 7-day delayed recall accuracy on explored concepts.
- **Secondary outcomes:** Rabbit-hole depth (`go_deeper` transitions per session), bookmark rate, and `not_interested` rate.
- **Interpretation rule:** If `sort=ranked` increases scroll time or clicks without improving delayed recall over `sort=random`, it is optimizing engagement, not learning.

---

## Explicit Limitations & Guardrails

Every number printed by `eval-cards` or `/stats` has boundaries on what it can prove:

1. **Small-sample noise:** Early personal feeds often have fewer than 30 human ratings in `card_feedback`. A 90% vs. 70% approval rate across 10 cards is noise, not proof that a persona or prompt change worked. Always report raw counts (`n`) alongside percentages and avoid tuning prompts on fewer than ~15–20 labeled examples.
2. **Judge-model self-bias:** When the same provider/model family generates the card and judges its faithfulness (e.g., `gemini-2.5-flash` judging `gemini-2.5-flash`), the judge tends to be lenient on its own phrasing style. Periodically cross-check with a different judge model or human spot-checks.
3. **Cold-start & selection bias:** Users only rate cards that *already passed* `quality_score >= 0.6`. That means `card_feedback` tells you the **false-positive rate** above `0.6`, but it cannot directly measure the **false-negative rate** (good cards wrongly discarded below `0.6`) unless you periodically sample and inspect rejected drafts.
4. **In-sample vs. out-of-sample prompt tuning:** Running `tune-analogies` on all past feedback and then evaluating on those same concepts measures training fit, not generalization. Hold out a small set of unseen concepts (or newly ingested documents) to verify that prompt updates actually improve new cards.
5. **No silent failures:** Use `uv run eval-cards --check` after prompt edits, model swaps, or chunker changes so regressions fail loudly instead of quietly degrading the feed.
