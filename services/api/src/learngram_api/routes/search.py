"""Full-text & hybrid semantic search across concepts (nodes) and quality-passing cards.

GET /search?q=...&topic=...&limit=10&mode=lexical|hybrid

In `hybrid` mode, embeds the query via `get_embedding_provider()` and combines
pgvector cosine rank with full-text rank using Reciprocal Rank Fusion (RRF, k=60).
If embedding fails or is unavailable, gracefully falls back to lexical search.
"""
import logging
from typing import Literal

from fastapi import APIRouter, Query

from learngram_shared.db.pool import get_pool
from learngram_shared.embeddings.factory import get_embeddings
from learngram_shared.vectors import to_pgvector

from ..models import NodeSummary, SearchResponse
from .feed import CARD_HYDRATED_SELECT, MIN_FEED_QUALITY, row_to_feed_card

logger = logging.getLogger(__name__)
router = APIRouter()

_RRF_K = 60


def get_embedding_provider():
    """Return the configured embedding provider (wrapped for testability)."""
    return get_embeddings()


def _try_embed_query(text: str) -> str | None:
    """Best-effort query embedding formatted as a pgvector literal; None on failure."""
    try:
        provider = get_embedding_provider()
        vectors = provider.embed([text], task="query")
        if not vectors or not vectors[0]:
            return None
        return to_pgvector(vectors[0])
    except Exception as exc:  # noqa: BLE001 — graceful fallback to lexical
        logger.warning("Hybrid search embedding unavailable, falling back to lexical: %s", exc)
        return None


@router.get("/search", response_model=SearchResponse)
def search(
    q: str = Query(default=""),
    topic: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    mode: Literal["lexical", "hybrid"] = Query(default="lexical"),
) -> SearchResponse:
    cleaned = q.strip()
    if not cleaned:
        return SearchResponse(query=q, nodes=[], cards=[])

    query_vec: str | None = _try_embed_query(cleaned) if mode == "hybrid" else None
    like_pattern = f"%{cleaned}%"
    candidate_limit = max(limit * 3, 30)

    pool = get_pool()
    with pool.connection() as conn:
        node_where = [
            """(
                to_tsvector('english', coalesce(name, '') || ' ' || coalesce(short_description, '') || ' ' || coalesce(topic, ''))
                    @@ websearch_to_tsquery('english', %s)
                OR name ILIKE %s
                OR short_description ILIKE %s
                OR slug ILIKE %s
            )"""
        ]
        node_params: list = [cleaned, like_pattern, cleaned, like_pattern, like_pattern, like_pattern]
        if topic is not None:
            node_where.append("topic = %s")
            node_params.append(topic)

        if query_vec is not None:
            vec_node_where = ["embedding IS NOT NULL"]
            vec_node_params: list = [query_vec]
            if topic is not None:
                vec_node_where.append("topic = %s")
                vec_node_params.append(topic)

            node_rows = conn.execute(
                f"""
                WITH lex AS (
                    SELECT id,
                           ROW_NUMBER() OVER (
                               ORDER BY ts_rank(
                                   to_tsvector('english', coalesce(name, '') || ' ' || coalesce(short_description, '') || ' ' || coalesce(topic, '')),
                                   websearch_to_tsquery('english', %s)
                               ) + CASE WHEN name ILIKE %s THEN 1.0 ELSE 0.0 END DESC,
                               depth_level ASC, name ASC
                           ) AS rnk
                    FROM nodes
                    WHERE {" AND ".join(node_where)}
                    LIMIT %s
                ),
                vec AS (
                    SELECT id,
                           ROW_NUMBER() OVER (
                               ORDER BY embedding <=> %s::vector ASC, depth_level ASC, name ASC
                           ) AS rnk
                    FROM nodes
                    WHERE {" AND ".join(vec_node_where)}
                    LIMIT %s
                ),
                fused AS (
                    SELECT COALESCE(lex.id, vec.id) AS id,
                           COALESCE(1.0 / ({_RRF_K} + lex.rnk), 0.0)
                           + COALESCE(1.0 / ({_RRF_K} + vec.rnk), 0.0) AS rrf_score
                    FROM lex
                    FULL OUTER JOIN vec ON lex.id = vec.id
                )
                SELECT n.id, n.name, n.slug, n.short_description, n.topic, n.depth_level, f.rrf_score
                FROM fused f
                JOIN nodes n ON n.id = f.id
                ORDER BY f.rrf_score DESC, n.depth_level ASC, n.name ASC
                LIMIT %s
                """,
                [*node_params, candidate_limit, *vec_node_params, candidate_limit, limit],
            ).fetchall()
        else:
            node_rows = conn.execute(
                f"""
                SELECT id, name, slug, short_description, topic, depth_level,
                       ts_rank(
                           to_tsvector('english', coalesce(name, '') || ' ' || coalesce(short_description, '') || ' ' || coalesce(topic, '')),
                           websearch_to_tsquery('english', %s)
                       ) + CASE WHEN name ILIKE %s THEN 1.0 ELSE 0.0 END AS score
                FROM nodes
                WHERE {" AND ".join(node_where)}
                ORDER BY score DESC, depth_level ASC, name ASC
                LIMIT %s
                """,
                [*node_params, limit],
            ).fetchall()

        nodes = [
            NodeSummary(
                id=str(r[0]),
                name=r[1],
                slug=r[2],
                short_description=r[3],
                topic=r[4],
                depth_level=int(r[5]),
            )
            for r in node_rows
        ]

        has_persona = conn.execute(
            "SELECT EXISTS(SELECT 1 FROM cards WHERE persona_id IS NOT NULL)"
        ).fetchone()[0]

        base_card_where = ["c.quality_score >= %s"]
        base_card_params: list = [MIN_FEED_QUALITY]
        if has_persona:
            base_card_where.append("c.persona_id IS NOT NULL")
        if topic is not None:
            base_card_where.append("n.topic = %s")
            base_card_params.append(topic)

        lex_card_where = [
            *base_card_where,
            """(
                to_tsvector('english', coalesce(c.hook, '') || ' ' || coalesce(c.body, ''))
                    @@ websearch_to_tsquery('english', %s)
                OR c.hook ILIKE %s
                OR c.body ILIKE %s
                OR n.name ILIKE %s
            )""",
        ]
        lex_card_params: list = [
            cleaned,
            *base_card_params,
            cleaned,
            like_pattern,
            like_pattern,
            like_pattern,
        ]

        if query_vec is not None:
            card_rows = conn.execute(
                f"""
                WITH lex AS (
                    SELECT c.id,
                           ROW_NUMBER() OVER (
                               ORDER BY ts_rank(
                                   to_tsvector('english', coalesce(c.hook, '') || ' ' || coalesce(c.body, '')),
                                   websearch_to_tsquery('english', %s)
                               ) + COALESCE(c.quality_score, 0.0) * 0.25 DESC,
                               c.created_at DESC, c.id DESC
                           ) AS rnk
                    FROM cards c
                    JOIN nodes n ON n.id = c.node_id
                    WHERE {" AND ".join(lex_card_where)}
                    LIMIT %s
                ),
                vec AS (
                    SELECT c.id,
                           ROW_NUMBER() OVER (
                               ORDER BY n.embedding <=> %s::vector ASC,
                                        COALESCE(c.quality_score, 0.0) DESC,
                                        c.id DESC
                           ) AS rnk
                    FROM cards c
                    JOIN nodes n ON n.id = c.node_id
                    WHERE n.embedding IS NOT NULL AND {" AND ".join(base_card_where)}
                    LIMIT %s
                ),
                fused AS (
                    SELECT COALESCE(lex.id, vec.id) AS id,
                           COALESCE(1.0 / ({_RRF_K} + lex.rnk), 0.0)
                           + COALESCE(1.0 / ({_RRF_K} + vec.rnk), 0.0) AS rrf_score
                    FROM lex
                    FULL OUTER JOIN vec ON lex.id = vec.id
                )
                SELECT {CARD_HYDRATED_SELECT}, f.rrf_score
                FROM fused f
                JOIN cards c ON c.id = f.id
                JOIN nodes n ON n.id = c.node_id
                LEFT JOIN personas p ON p.id = c.persona_id
                ORDER BY f.rrf_score DESC, c.created_at DESC, c.id DESC
                LIMIT %s
                """,
                [*lex_card_params, candidate_limit, query_vec, *base_card_params, candidate_limit, limit],
            ).fetchall()
        else:
            card_rows = conn.execute(
                f"""
                SELECT {CARD_HYDRATED_SELECT},
                       ts_rank(
                           to_tsvector('english', coalesce(c.hook, '') || ' ' || coalesce(c.body, '')),
                           websearch_to_tsquery('english', %s)
                       ) + COALESCE(c.quality_score, 0.0) * 0.25 AS score
                FROM cards c
                JOIN nodes n ON n.id = c.node_id
                LEFT JOIN personas p ON p.id = c.persona_id
                WHERE {" AND ".join(lex_card_where)}
                ORDER BY score DESC, c.created_at DESC, c.id DESC
                LIMIT %s
                """,
                [*lex_card_params, limit],
            ).fetchall()

        cards = [row_to_feed_card(r) for r in card_rows]

    return SearchResponse(query=cleaned, nodes=nodes, cards=cards)
