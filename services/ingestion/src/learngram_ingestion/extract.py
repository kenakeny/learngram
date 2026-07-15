"""
LLM extraction job — reads unprocessed documents, proposes new nodes/edges.

Usage:  uv run extract [--limit N] [--doc-id UUID]
"""
import json
import re
import sys
import time
import uuid

import psycopg

from learngram_shared.config import settings
from learngram_shared.llm.factory import get_llm

from .generate import RateLimiter, generate_with_retry
from .text_utils import chunk as _chunk

RATE_DELAY = 0    # seconds between Ollama calls

PROMPT_TEMPLATE = """\
You are building a technical knowledge graph. Analyze the text below and \
extract concepts that could extend the graph.

Existing nodes (do NOT propose these — use their slugs in edges instead):
{existing_nodes}

Existing topics (reuse one of these when a concept reasonably fits it):
{existing_topics}

Document title: {title}
---
{chunk}
---

Respond with ONLY a valid JSON object. No explanation, no markdown, just JSON.

{{
  "new_nodes_proposed": [
    {{
      "name": "Human-readable name",
      "slug": "kebab-case-unique-slug",
      "short_description": "One factual sentence, max 150 chars.",
      "topic": "lowercase-kebab-topic",
      "depth_level": <integer 1-5>
    }}
  ],
  "edges_proposed": [
    {{
      "from_slug": "slug-of-source-node",
      "to_slug": "slug-of-target-node",
      "relationship_type": "<one of: prerequisite_of|alternative_to|used_in|example_of|trades_off_with|related_to|evolved_from>",
      "weight": <float 0.5-1.5>
    }}
  ],
  "existing_nodes_referenced": ["slug1", "slug2"]
}}

Rules:
- Only propose nodes for concepts NOT in the existing list above.
- Edges can connect existing nodes to each other OR to newly proposed nodes.
- depth_level: 1=intro, 2=foundational, 3=intermediate, 4=advanced, 5=specialist.
- topic: prefer reusing an existing topic above; only invent a new one for a
  genuinely different area. Keep topics broad and lowercase-kebab (1-3 words),
  e.g. "databases", "stream-processing" — not a per-concept label.
- If nothing new is found, return empty arrays — do not invent content.
"""

VALID_REL = {"prerequisite_of", "alternative_to", "used_in", "example_of", "trades_off_with", "related_to", "evolved_from"}


def _normalize_topic(raw: str) -> str:
    """Coerce an LLM topic into a clean lowercase-kebab slug (max 40 chars)."""
    slug = re.sub(r"[^a-z0-9]+", "-", str(raw).strip().lower()).strip("-")
    return slug[:40]


def _extract_json(raw: str) -> dict:
    """Parse JSON from LLM response, tolerating surrounding text."""
    raw = raw.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Try to find a JSON object in the response
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        if match:
            return json.loads(match.group())
        raise


# Concept names are short noun phrases. Anything with code characters or
# sentence shape is the extractor echoing source text back (the graph used to
# contain nodes literally named "… defined by s, X).shape.").
_NAME_CODE_CHARS = re.compile(r"[`{}=;|<>#\\]|\)\.|\.\w+\(")


def _validate_name(name: str) -> str | None:
    if len(name) > 60:
        return "name too long (max 60 chars)"
    if len(name.split()) > 8:
        return "name too wordy (max 8 words)"
    if name.endswith("."):
        return "name looks like a sentence"
    if _NAME_CODE_CHARS.search(name):
        return "name contains code fragments"
    return None


def _validate_node(n: dict, existing_slugs: set[str]) -> str | None:
    """Return error string or None if valid."""
    for f in ("name", "slug", "short_description", "topic", "depth_level"):
        if f not in n:
            return f"missing field {f!r}"
    name_err = _validate_name(str(n["name"]).strip())
    if name_err:
        return name_err
    n["topic"] = _normalize_topic(n["topic"])  # AI-judged, free-form → normalized
    if not n["topic"]:
        return "empty topic"
    if n["slug"] in existing_slugs:
        return f"slug {n['slug']!r} already exists"
    if not re.match(r"^[a-z0-9-]+$", n["slug"]):
        return f"invalid slug {n['slug']!r}"
    if not isinstance(n["depth_level"], int) or not 1 <= n["depth_level"] <= 5:
        return "depth_level must be int 1-5"
    if len(n["short_description"]) > 200:
        return "short_description too long"
    return None


def _validate_edge(e: dict, all_slugs: set[str]) -> str | None:
    for f in ("from_slug", "to_slug", "relationship_type"):
        if f not in e:
            return f"missing field {f!r}"
    if e["relationship_type"] not in VALID_REL:
        return f"invalid relationship_type {e['relationship_type']!r}"
    if e["from_slug"] not in all_slugs:
        return f"unknown from_slug {e['from_slug']!r}"
    if e["to_slug"] not in all_slugs:
        return f"unknown to_slug {e['to_slug']!r}"
    if e["from_slug"] == e["to_slug"]:
        return "self-loop"
    return None


def process_document(conn: psycopg.Connection, doc_id: uuid.UUID, title: str,
                     text: str, existing_nodes: list[dict], llm,
                     existing_topics: list[str] | None = None,
                     limiter: RateLimiter | None = None) -> tuple[int, int]:
    """Extract proposals from one document. Returns (nodes_added, edges_added)."""
    existing_slugs = {n["slug"] for n in existing_nodes}
    node_list_str  = "\n".join(f"  - {n['slug']} ({n['name']})" for n in existing_nodes)
    topic_list_str = "\n".join(f"  - {t}" for t in (existing_topics or [])) or "  (none yet)"
    limiter = limiter or RateLimiter(settings.llm_rpm)

    chunks         = _chunk(text)
    session_slugs  = set(existing_slugs)   # grows as we propose new nodes
    nodes_added = edges_added = 0

    for i, chunk in enumerate(chunks, 1):
        print(f"    chunk {i}/{len(chunks)} …", end=" ", flush=True)
        prompt = PROMPT_TEMPLATE.format(
            existing_nodes=node_list_str,
            existing_topics=topic_list_str,
            title=title,
            chunk=chunk,
        )

        try:
            raw = generate_with_retry(prompt, None, llm, limiter)
            data = _extract_json(raw if isinstance(raw, str) else json.dumps(raw))
        except Exception as e:
            print(f"LLM/parse error: {e}")
            if RATE_DELAY > 0:
                time.sleep(RATE_DELAY)
            continue

        proposed_nodes = data.get("new_nodes_proposed") or []
        proposed_edges = data.get("edges_proposed") or []

        # Insert node proposals
        new_in_chunk: set[str] = set()
        for node in proposed_nodes:
            err = _validate_node(node, session_slugs | new_in_chunk)
            if err:
                continue
            # Check for duplicate proposal
            dup = conn.execute(
                "SELECT 1 FROM proposals WHERE kind='node' AND payload->>'slug' = %s",
                (node["slug"],),
            ).fetchone()
            if dup:
                new_in_chunk.add(node["slug"])   # might still be referenced in edges
                continue
            conn.execute(
                "INSERT INTO proposals (document_id, kind, payload) VALUES (%s, 'node', %s)",
                (doc_id, json.dumps(node)),
            )
            new_in_chunk.add(node["slug"])
            nodes_added += 1

        session_slugs |= new_in_chunk

        # Insert edge proposals
        for edge in proposed_edges:
            err = _validate_edge(edge, session_slugs)
            if err:
                continue
            dup = conn.execute(
                """SELECT 1 FROM proposals WHERE kind='edge'
                   AND payload->>'from_slug' = %s
                   AND payload->>'to_slug'   = %s
                   AND payload->>'relationship_type' = %s""",
                (edge["from_slug"], edge["to_slug"], edge["relationship_type"]),
            ).fetchone()
            if dup:
                continue
            edge.setdefault("weight", 1.0)
            conn.execute(
                "INSERT INTO proposals (document_id, kind, payload) VALUES (%s, 'edge', %s)",
                (doc_id, json.dumps(edge)),
            )
            edges_added += 1

        conn.commit()
        print(f"{nodes_added}n {edges_added}e so far")
        time.sleep(RATE_DELAY)

    return nodes_added, edges_added


def load_existing_topics(conn: psycopg.Connection) -> list[str]:
    """Current topic vocabulary — fed to the extractor so it reuses, not fragments."""
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT topic FROM nodes WHERE topic IS NOT NULL ORDER BY topic"
    ).fetchall()]


def main() -> None:
    args    = sys.argv[1:]
    limit   = int(args[args.index("--limit") + 1]) if "--limit" in args else 50
    doc_id  = args[args.index("--doc-id") + 1]    if "--doc-id" in args else None

    llm = get_llm()
    limiter = RateLimiter(settings.llm_rpm)
    model = settings.gemini_gen_model if settings.llm_provider == "gemini" else settings.ollama_gen_model
    print(f"LLM provider: {settings.llm_provider} / model: {model} ({settings.llm_rpm} rpm)")

    with psycopg.connect(settings.database_url) as conn:
        # Load current nodes + topic vocabulary
        existing_nodes = [
            {"slug": r[0], "name": r[1]}
            for r in conn.execute("SELECT slug, name FROM nodes ORDER BY name").fetchall()
        ]
        existing_topics = load_existing_topics(conn)

        # Select documents to process
        if doc_id:
            docs = conn.execute(
                "SELECT id, title, cleaned_text FROM documents WHERE id = %s",
                (doc_id,),
            ).fetchall()
        else:
            docs = conn.execute(
                """
                SELECT d.id, d.title, d.cleaned_text
                FROM documents d
                WHERE d.cleaned_text IS NOT NULL
                  AND d.processed_at IS NULL
                ORDER BY d.ingested_at
                LIMIT %s
                """,
                (limit,),
            ).fetchall()

    if not docs:
        print("No unprocessed documents found. Run ingest-primer or ingest-blogs first.")
        return

    print(f"Processing {len(docs)} document(s) …\n")
    total_n = total_e = 0

    with psycopg.connect(settings.database_url) as conn:
        for doc in docs:
            doc_id_val, title, text = doc
            if not text:
                continue
            print(f"  [{doc_id_val}] {title[:70]}")
            n, e = process_document(
                conn, doc_id_val, title, text, existing_nodes, llm, existing_topics, limiter=limiter
            )
            conn.execute("UPDATE documents SET processed_at = NOW() WHERE id = %s", (doc_id_val,))
            conn.commit()
            total_n += n
            total_e += e
            print(f"    → {n} node proposals, {e} edge proposals\n")

    print(f"Extraction complete. Total: {total_n} node proposals, {total_e} edge proposals.")
    print("Run `uv run review` to approve them.")
