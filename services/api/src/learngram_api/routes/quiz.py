"""Active-recall quiz candidate selection for agent-driven tutoring.

GET /quiz/next?topic=...&limit=3
Selects concepts due for review (saved/explored stalest-first, then unexplored
foundational concepts) and returns each node with its quality-passing cards,
prerequisites, and source document chunks for grounded answer verification.
"""
from fastapi import APIRouter, Query

from learngram_shared.db.pool import get_pool

from ..models import (
    NodeSummary,
    QuizCandidate,
    QuizGroundingChunk,
    QuizNextResponse,
)
from .feed import CARD_HYDRATED_SELECT, MIN_FEED_QUALITY, row_to_feed_card

router = APIRouter()


def _reason_for_candidate(saved_count: int, explored_count: int, last_reviewed_at: str | None) -> str:
    if saved_count > 0:
        return "Saved concept due for active-recall review"
    if explored_count > 0:
        return "Previously explored concept — check retention"
    return "Unexplored concept ready to learn"


@router.get("/quiz/next", response_model=QuizNextResponse)
def get_quiz_next(
    topic: str | None = Query(default=None),
    limit: int = Query(default=3, ge=1, le=10),
) -> QuizNextResponse:
    pool = get_pool()
    with pool.connection() as conn:
        where_clauses = [
            "EXISTS (SELECT 1 FROM cards c WHERE c.node_id = n.id AND c.quality_score >= %s)"
        ]
        params: list = [MIN_FEED_QUALITY]
        if topic:
            where_clauses.append("n.topic = %s")
            params.append(topic)

        where_sql = " AND ".join(where_clauses)
        candidate_rows = conn.execute(
            f"""
            SELECT
                n.id, n.name, n.slug, n.short_description, n.topic, n.depth_level,
                COALESCE(i_stats.saved_count, 0) AS saved_count,
                COALESCE(i_stats.explored_count, 0) AS explored_count,
                COALESCE(i_stats.not_interested_count, 0) AS not_interested_count,
                i_stats.last_reviewed_at,
                COUNT(*) OVER() AS total_candidates
            FROM nodes n
            LEFT JOIN (
                SELECT
                    node_id,
                    COUNT(*) FILTER (WHERE event_type = 'save') AS saved_count,
                    COUNT(*) FILTER (WHERE event_type IN ('go_deeper', 'view', 'linger')) AS explored_count,
                    COUNT(*) FILTER (WHERE event_type = 'not_interested') AS not_interested_count,
                    MAX(created_at) FILTER (WHERE event_type IN ('save', 'go_deeper', 'view', 'linger')) AS last_reviewed_at
                FROM interactions
                GROUP BY node_id
            ) i_stats ON i_stats.node_id = n.id
            WHERE {where_sql}
            ORDER BY
                CASE
                    WHEN COALESCE(i_stats.not_interested_count, 0) > 0 THEN 3
                    WHEN COALESCE(i_stats.saved_count, 0) > 0 THEN 0
                    WHEN COALESCE(i_stats.explored_count, 0) > 0 THEN 1
                    ELSE 2
                END ASC,
                i_stats.last_reviewed_at ASC NULLS FIRST,
                n.depth_level ASC,
                n.slug ASC
            LIMIT %s
            """,
            (*params, limit),
        ).fetchall()

        if not candidate_rows:
            return QuizNextResponse(items=[], total_candidates=0)

        total_candidates = int(candidate_rows[0][10])
        items: list[QuizCandidate] = []

        for row in candidate_rows:
            node = NodeSummary(
                id=str(row[0]),
                name=row[1],
                slug=row[2],
                short_description=row[3],
                topic=row[4],
                depth_level=int(row[5]),
            )
            saved_count = int(row[6] or 0)
            explored_count = int(row[7] or 0)
            last_reviewed = row[9].isoformat() if hasattr(row[9], "isoformat") else (str(row[9]) if row[9] else None)

            prereq_rows = conn.execute(
                """
                SELECT n.id, n.name, n.slug, n.short_description, n.topic, n.depth_level
                FROM edges e
                JOIN nodes n ON n.id = e.from_node_id
                WHERE e.to_node_id = %s AND e.relationship_type = 'prerequisite_of'
                ORDER BY e.weight DESC, n.name ASC
                LIMIT 5
                """,
                (node.id,),
            ).fetchall()
            prerequisites = [
                NodeSummary(
                    id=str(pr[0]),
                    name=pr[1],
                    slug=pr[2],
                    short_description=pr[3],
                    topic=pr[4],
                    depth_level=int(pr[5]),
                )
                for pr in prereq_rows
            ]

            card_rows = conn.execute(
                f"""
                {CARD_HYDRATED_SELECT}
                WHERE c.node_id = %s AND c.quality_score >= %s
                ORDER BY c.quality_score DESC, c.created_at DESC
                LIMIT 4
                """,
                (node.id, MIN_FEED_QUALITY),
            ).fetchall()
            cards = [row_to_feed_card(cr) for cr in card_rows]

            chunk_rows = conn.execute(
                """
                SELECT d.title, d.source_url, dc.content
                FROM source_links sl
                JOIN documents d ON d.id = sl.document_id
                JOIN document_chunks dc ON dc.document_id = d.id
                WHERE sl.node_id = %s
                ORDER BY dc.chunk_index ASC
                LIMIT 3
                """,
                (node.id,),
            ).fetchall()
            grounding_chunks = [
                QuizGroundingChunk(
                    document_title=ch[0],
                    source_url=ch[1],
                    content=(ch[2] or "")[:800],
                )
                for ch in chunk_rows
            ]

            items.append(
                QuizCandidate(
                    node=node,
                    reason=_reason_for_candidate(saved_count, explored_count, last_reviewed),
                    saved_count=saved_count,
                    last_reviewed_at=last_reviewed,
                    prerequisites=prerequisites,
                    cards=cards,
                    grounding_chunks=grounding_chunks,
                )
            )

        return QuizNextResponse(items=items, total_candidates=total_candidates)
