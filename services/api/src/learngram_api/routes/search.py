"""Full-text & substring search across concepts (nodes) and quality-passing cards.

GET /search?q=...&topic=...&limit=10
"""
from fastapi import APIRouter, Query

from learngram_shared.db.pool import get_pool

from ..models import NodeSummary, SearchResponse
from .feed import CARD_HYDRATED_SELECT, MIN_FEED_QUALITY, row_to_feed_card

router = APIRouter()


@router.get("/search", response_model=SearchResponse)
def search(
    q: str = Query(default=""),
    topic: str | None = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
) -> SearchResponse:
    cleaned = q.strip()
    if not cleaned:
        return SearchResponse(query=q, nodes=[], cards=[])

    like_pattern = f"%{cleaned}%"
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

        card_where = [
            "c.quality_score >= %s",
            """(
                to_tsvector('english', coalesce(c.hook, '') || ' ' || coalesce(c.body, ''))
                    @@ websearch_to_tsquery('english', %s)
                OR c.hook ILIKE %s
                OR c.body ILIKE %s
                OR n.name ILIKE %s
            )""",
        ]
        card_params: list = [
            cleaned,
            MIN_FEED_QUALITY,
            cleaned,
            like_pattern,
            like_pattern,
            like_pattern,
        ]
        if has_persona:
            card_where.append("c.persona_id IS NOT NULL")
        if topic is not None:
            card_where.append("n.topic = %s")
            card_params.append(topic)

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
            WHERE {" AND ".join(card_where)}
            ORDER BY score DESC, c.created_at DESC, c.id DESC
            LIMIT %s
            """,
            [*card_params, limit],
        ).fetchall()

        cards = [row_to_feed_card(r) for r in card_rows]

    return SearchResponse(query=cleaned, nodes=nodes, cards=cards)
