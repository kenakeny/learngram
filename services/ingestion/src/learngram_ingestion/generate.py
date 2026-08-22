"""
Card generation — one brainrot LLM call per node, fanned out into
pattern / analogy / meme feed cards.

Usage:
  uv run generate              # generate for all nodes without a card
  uv run generate --limit 10   # cap at 10 nodes
  uv run generate --regen      # regenerate even nodes that already have cards
"""
import json
import re
import sys
import time
from pathlib import Path

import psycopg

from learngram_shared.config import settings
from learngram_shared.embeddings.factory import get_embeddings
from learngram_shared.llm.factory import get_llm

from .retrieval import retrieve_grounding

REQUIRED_FIELDS = ("explanation", "analogy", "why_it_works", "takeaway", "meme_caption")


class RateLimiter:
    """Spaces calls to stay under a requests-per-minute ceiling."""

    def __init__(self, rpm: int) -> None:
        self._min_interval = 60.0 / rpm if rpm > 0 else 0.0
        self._last = 0.0

    def wait(self) -> None:
        elapsed = time.monotonic() - self._last
        sleep_for = self._min_interval - elapsed
        if sleep_for > 0:
            time.sleep(sleep_for)
        self._last = time.monotonic()


def _retry_after_seconds(err: Exception, attempt: int) -> float:
    """Honor a server-provided retry delay if present, else exponential backoff."""
    m = re.search(r"retry.?(?:after|delay)\D*(\d+(?:\.\d+)?)", str(err), re.IGNORECASE)
    if m:
        return float(m.group(1))
    return min(60.0, 2.0**attempt)  # 2, 4, 8, 16, 32, capped at 60s


def _is_rate_limit(err: Exception) -> bool:
    s = str(err).lower()
    return "429" in s or "resource_exhausted" in s or "rate limit" in s or "quota" in s


def generate_with_retry(prompt: str, schema: dict | None, llm, limiter: RateLimiter) -> str | dict:
    """Call the LLM, respecting the rate limit and retrying on 429/quota errors."""
    for attempt in range(settings.llm_max_retries):
        limiter.wait()
        try:
            return llm.generate(prompt, schema=schema)
        except Exception as e:
            if not _is_rate_limit(e) or attempt == settings.llm_max_retries - 1:
                raise
            backoff = _retry_after_seconds(e, attempt)
            print(f"\n    rate limited — backing off {backoff:.0f}s (attempt {attempt + 1})", flush=True)
            time.sleep(backoff)
    raise RuntimeError("unreachable")

# Prompt foundations live in editable .md files:
#   generation_rules.md — universal do/don't rules shared by EVERY generation
#     path (analogy cards here, persona posts in personas.py).
#   analogy_system.md — the analogy voice/style, which a human-feedback tuning
#     job evolves over time (see tune_analogies.py).
# We load them at runtime and inject them as {system}. Everything the model
# MUST emit — the JSON schema, the concept context, and the RAG grounding —
# stays in code below.
_PROMPTS_DIR = Path(__file__).parent / "prompts"
_RULES_PATH = _PROMPTS_DIR / "generation_rules.md"
_SYSTEM_PROMPT_PATH = _PROMPTS_DIR / "analogy_system.md"


def load_generation_rules() -> str:
    """Read the universal do/don't rules shared by all generation paths."""
    return _RULES_PATH.read_text(encoding="utf-8").strip()


def load_system_prompt() -> str:
    """Universal rules + the evolving analogy voice, as one system block."""
    voice = _SYSTEM_PROMPT_PATH.read_text(encoding="utf-8").strip()
    return f"{load_generation_rules()}\n\n---\n\n{voice}"


PROMPT_TEMPLATE = """\
{system}

Context (retrieved from the knowledge graph):
- Concept: {name}
- What it is: {desc}
- Topic: {topic}
- Related concepts:
{related_str}

Source facts (retrieved from real technical docs; your explanation MUST be \
consistent with these and should draw a concrete detail from them):
{grounding_str}

Given the context above:
1. Explain it normally in 100 words or less.
2. Create an absurd analogy from a completely different domain \
(cooking, dating, gym culture, MMOs, reality TV, anywhere but computing).
3. Explain why the analogy actually works.
4. Give a memorable one-line takeaway (ONE sentence, max 100 characters).
5. Generate a meme caption (max 140 characters, actual meme format, actually funny).

Example of GOOD output (for "Load Balancer"):
{{"explanation": "A load balancer sits in front of your servers and spreads \
incoming requests across them so no single server melts. It health-checks \
backends and stops routing to dead ones.", \
"analogy": "It's the bouncer at a club with five identical dance floors. \
Everyone lines up at one door, and the bouncer points each person to whichever \
floor is emptiest. If floor 3 catches fire, he just stops sending people there.", \
"why_it_works": "The bouncer never dances himself, he only routes. Same with \
the load balancer: it does no business logic, it just distributes and watches health.", \
"takeaway": "one entrance, many rooms, and the bouncer never lies about capacity", \
"meme_caption": "nobody: / my single EC2 instance at 3am during a product launch: \
it's free real estate"}}

Respond with ONLY a valid JSON object (no markdown, no explanation):
{{"explanation": "...", "analogy": "...", "why_it_works": "...", "takeaway": "...", "meme_caption": "..."}}
"""


def _truncate(text: str, limit: int) -> str:
    """Cut at a word boundary, never mid-word."""
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0]
    return cut + "…"


def format_retry_feedback(issue: str) -> str:
    """Build the corrective block appended to a prompt on a single quality-gate retry."""
    return (
        "\n\nREVISION REQUIRED: A fact-checker rejected your previous draft for the "
        f"following reason:\n- {issue.strip()}\n"
        "Fix that specific issue using ONLY the source facts above. Keep all other "
        "rules and JSON formatting intact."
    )


def _should_retry_quality(quality: float, issue: str) -> bool:
    """Retry once only when the judge rejected with actionable feedback (not a judge error)."""
    return quality < MIN_QUALITY and bool(issue) and not issue.startswith("judge failed:")


def build_prompt(
    node: dict,
    edges: list[dict],
    grounding: list[dict],
    feedback: str | None = None,
) -> str:
    related = [
        f"  - {e['related_name']} ({e['relationship_type'].replace('_', ' ')})"
        for e in edges[:5]
    ]
    related_str = "\n".join(related) if related else "  (none)"

    # Full chunk text, not a 400-char stub — the sentence that matched the
    # query can be anywhere in the chunk. Chunks are already sized (~1600 chars).
    grounding_str = "\n".join(
        f'  - "{_truncate(g["content"], 1800)}"  (source: {g["title"]})'
        for g in grounding
    )

    prompt = PROMPT_TEMPLATE.format(
        system=load_system_prompt(),
        name=node["name"],
        desc=node["short_description"],
        topic=node["topic"],
        related_str=related_str,
        grounding_str=grounding_str,
    )
    if feedback and feedback.strip():
        prompt += format_retry_feedback(feedback)
    return prompt


def generate_parts(
    node: dict,
    edges: list[dict],
    grounding: list[dict],
    llm,
    limiter: RateLimiter,
    feedback: str | None = None,
) -> dict | None:
    """One LLM call → dict with the 5 brainrot parts, or None on failure."""
    prompt = build_prompt(node, edges, grounding, feedback=feedback)

    try:
        schema = {
            "type": "object",
            "properties": {f: {"type": "string"} for f in REQUIRED_FIELDS},
            "required": list(REQUIRED_FIELDS),
        }
        result = generate_with_retry(prompt, schema, llm, limiter)
        if not isinstance(result, dict):
            result = json.loads(result)
    except Exception as e:
        print(f"LLM error: {e}")
        return None

    parts = {f: str(result.get(f, "")).strip() for f in REQUIRED_FIELDS}
    missing = [f for f in REQUIRED_FIELDS if not parts[f]]
    if missing:
        print(f"missing fields: {', '.join(missing)} — skipping")
        return None
    return parts


# Cards scoring below this on the faithfulness check are discarded instead of
# shipped to the feed. Judged 0-10, stored as quality_score 0.0-1.0.
MIN_QUALITY = 0.6

JUDGE_PROMPT = """\
You are a strict technical fact-checker reviewing a social-media study card.

Source facts (ground truth):
{grounding_str}

Card content to check:
{content}

Check ONLY factual accuracy: does the card contradict the source facts, or
invent specific technical claims (numbers, APIs, behaviors, limitations) that
the sources don't support? Analogies, jokes, and informal tone are fine and
must NOT lower the score — score the underlying technical claims.

Respond with ONLY a JSON object:
{{"score": <integer 0-10, 10 = every technical claim is accurate>, "issue": "<one short sentence describing the worst inaccuracy, or empty string>"}}
"""

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "integer"}, "issue": {"type": "string"}},
    "required": ["score"],
}


def judge_faithfulness(content: str, grounding: list[dict], llm, limiter: RateLimiter) -> tuple[float, str]:
    """Score generated content against its grounding. Returns (0.0-1.0, issue).

    Fails closed: if the judge call itself errors, returns (0.0, reason) so the
    card is dropped rather than shipped unchecked.
    """
    grounding_str = "\n".join(f'  - "{_truncate(g["content"], 1800)}"' for g in grounding)
    prompt = JUDGE_PROMPT.format(grounding_str=grounding_str, content=content)
    try:
        result = generate_with_retry(prompt, JUDGE_SCHEMA, llm, limiter)
        if not isinstance(result, dict):
            result = json.loads(result)
        score = max(0, min(10, int(result["score"])))
    except Exception as e:
        return 0.0, f"judge failed: {e}"
    return score / 10.0, str(result.get("issue", "")).strip()


_ABBREV_END = re.compile(r"\b(?:e\.g|i\.e|vs|etc|dr|mr|mrs|ms|prof|st|jr|sr)\.$", re.IGNORECASE)


def _first_sentence(text: str) -> str:
    """Return the first sentence without splitting on common abbreviations like e.g. or Dr."""
    text = text.strip()
    if not text:
        return ""
    for match in re.finditer(r"[.!?](?:\s+|$)", text):
        end = match.start() + 1
        prefix = text[:end]
        if text[match.start()] == "." and _ABBREV_END.search(prefix):
            continue
        return prefix.strip()
    return text


def build_cards(parts: dict) -> list[dict]:
    """Fan the 5 parts into up to 3 feed cards."""
    analogy_hook = _truncate(_first_sentence(parts["analogy"]), 140)
    return [
        {"format": "pattern", "hook": _truncate(parts["takeaway"], 140),     "body": parts["explanation"]},
        {"format": "analogy", "hook": analogy_hook,                          "body": f"{parts['analogy']}\n\nWhy it works: {parts['why_it_works']}"},
        {"format": "meme",    "hook": _truncate(parts["meme_caption"], 140), "body": parts["explanation"]},
    ]


def generate_cards_for_nodes(conn, nodes, llm, embeddings, limiter,
                             progress=None, regen: bool = False) -> tuple[int, int]:
    """Generate RAG-grounded cards for each node row.

    `nodes` is a list of (id, name, slug, topic, depth_level, short_description).
    Returns (nodes_ok, cards_inserted). `progress(step, msg)` is called per node
    when supplied (used by the ingest pipeline to report status).
    """
    ok = cards_added = 0
    total = len(nodes)

    for i, row in enumerate(nodes, 1):
        node_id, name, slug, topic, depth_level, short_description = row
        node = {
            "id": node_id, "name": name, "slug": slug,
            "topic": topic, "depth_level": depth_level,
            "short_description": short_description,
        }

        # Related nodes via edges (both directions) — grounds the analogy
        edges = [
            {"related_name": r[0], "relationship_type": r[1]}
            for r in conn.execute(
                """
                SELECT n2.name, e.relationship_type
                FROM edges e
                JOIN nodes n2 ON n2.id = e.to_node_id
                WHERE e.from_node_id = %s
                UNION
                SELECT n2.name, e.relationship_type
                FROM edges e
                JOIN nodes n2 ON n2.id = e.from_node_id
                WHERE e.to_node_id = %s
                """,
                (node_id, node_id),
            ).fetchall()
        ]

        # RAG: retrieve grounding facts from source docs for this node.
        # No grounding → no card. Ungrounded generation is where hallucinated
        # "general knowledge" cards came from.
        grounding = retrieve_grounding(conn, embeddings, node)
        if not grounding:
            print(f"  {name[:50]} — no grounding retrieved, skipping")
            continue
        source_ids = list({str(g["document_id"]) for g in grounding})

        print(f"  {name[:50]} [{len(grounding)} facts]", end=" … ", flush=True)
        if progress:
            progress("generate", f"{i}/{total} · {name[:40]}")

        parts = generate_parts(node, edges, grounding, llm, limiter)
        if parts is None:
            print("failed")
            continue

        # Fact-check before shipping: score the technical content against the
        # grounding. If rejected with a reason, retry generation once with
        # corrective feedback and re-judge before discarding.
        def _checked_text(p: dict) -> str:
            return "\n".join(
                f"{f}: {p[f]}" for f in ("explanation", "why_it_works", "takeaway", "meme_caption")
            )

        quality, issue = judge_faithfulness(_checked_text(parts), grounding, llm, limiter)
        if _should_retry_quality(quality, issue):
            retry_parts = generate_parts(node, edges, grounding, llm, limiter, feedback=issue)
            if retry_parts is not None:
                retry_quality, retry_issue = judge_faithfulness(
                    _checked_text(retry_parts), grounding, llm, limiter
                )
                if retry_quality >= quality:
                    parts, quality, issue = retry_parts, retry_quality, retry_issue

        if quality < MIN_QUALITY:
            print(f"rejected (faithfulness {quality:.1f}: {issue or 'below threshold'})")
            continue

        if regen:
            conn.execute(
                "DELETE FROM cards WHERE node_id = %s AND persona_id IS NULL",
                (node_id,),
            )

        for card in build_cards(parts):
            cur = conn.execute(
                """
                INSERT INTO cards (node_id, hook, body, format, source_doc_ids, quality_score)
                VALUES (%s, %s, %s, %s::card_format, %s::uuid[], %s)
                ON CONFLICT DO NOTHING
                """,
                (node_id, card["hook"], card["body"], card["format"], source_ids, quality),
            )
            cards_added += cur.rowcount
        conn.commit()
        print(f"ok ({quality:.1f}) — {parts['meme_caption'][:55]!r}")
        ok += 1

    return ok, cards_added


def main() -> None:
    args  = sys.argv[1:]
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 100
    regen = "--regen" in args

    llm = get_llm()
    embeddings = get_embeddings()
    limiter = RateLimiter(settings.llm_rpm)
    model = settings.gemini_gen_model if settings.llm_provider == "gemini" else settings.ollama_gen_model
    print(f"LLM: {settings.llm_provider} / {model}  ({settings.llm_rpm} rpm)")

    with psycopg.connect(settings.database_url) as conn:
        if regen:
            nodes = conn.execute(
                "SELECT id, name, slug, topic, depth_level, short_description FROM nodes LIMIT %s",
                (limit,),
            ).fetchall()
        else:
            nodes = conn.execute(
                """
                SELECT n.id, n.name, n.slug, n.topic, n.depth_level, n.short_description
                FROM nodes n
                WHERE NOT EXISTS (SELECT 1 FROM cards c WHERE c.node_id = n.id AND c.persona_id IS NULL)
                LIMIT %s
                """,
                (limit,),
            ).fetchall()

        if not nodes:
            print("All nodes already have cards. Use --regen to regenerate.")
            return

        print(f"Generating cards for {len(nodes)} node(s)…\n")
        ok, cards = generate_cards_for_nodes(conn, nodes, llm, embeddings, limiter, regen=regen)

    print(f"\nDone. {ok} nodes → {cards} cards.")
    print("Refresh the feed to see them.")
