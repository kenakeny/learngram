"""RAG retrieval — find the source-document chunks that ground a node's card.

Given a node, embed a short query (name + description) and pull the nearest
`document_chunks` by cosine distance. These chunks become the concrete facts
the card generator must not contradict, and their document ids are recorded on
the card as provenance.
"""
from learngram_shared.config import settings
from learngram_shared.vectors import to_pgvector

# Cosine distance ranges 0 (identical) .. 2 (opposite). Chunks beyond this are
# too loosely related to be trustworthy grounding, so we drop them.
#
# Calibrated empirically (2026-07, nomic-embed-text WITH search_query/
# search_document prefixes, 120 sampled nodes): the 4th-best true match sits at
# p90 = 0.304 while a random chunk sits at p10 = 0.371 — 0.34 falls in the gap.
# Gemini embeddings have a wider cosine distance range, so they default to 0.50
# unless RAG_MAX_DISTANCE is explicitly set in .env.
MAX_DISTANCE = 0.34
_PROVIDER_DEFAULTS = {
    "ollama": 0.34,
    "gemini": 0.50,
}


def default_max_distance() -> float:
    """Resolve the active RAG cosine distance threshold from settings/provider."""
    if settings.rag_max_distance is not None:
        return settings.rag_max_distance
    return _PROVIDER_DEFAULTS.get(settings.embedding_provider, MAX_DISTANCE)


def retrieve_grounding(conn, embeddings, node: dict, k: int = 4,
                       max_distance: float | None = None) -> list[dict]:
    """Return up to `k` grounding chunks for a node, nearest first.

    Each item: {content, document_id, title, source_url, distance}.
    Returns [] when nothing relevant is indexed (e.g. no documents ingested yet).
    """
    threshold = default_max_distance() if max_distance is None else max_distance
    query = f"{node['name']}. {node['short_description']}"
    qvec = to_pgvector(embeddings.embed([query], task="query")[0])

    rows = conn.execute(
        """
        SELECT dc.content, d.id, d.title, d.source_url,
               dc.embedding <=> %s::vector AS distance
        FROM document_chunks dc
        JOIN documents d ON d.id = dc.document_id
        WHERE dc.embedding IS NOT NULL
        ORDER BY dc.embedding <=> %s::vector
        LIMIT %s
        """,
        (qvec, qvec, k),
    ).fetchall()

    return [
        {
            "content": r[0],
            "document_id": r[1],
            "title": r[2],
            "source_url": r[3],
            "distance": float(r[4]),
        }
        for r in rows
        if float(r[4]) <= threshold
    ]
