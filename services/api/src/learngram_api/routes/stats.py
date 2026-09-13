"""Learning progress & feedback analytics endpoints.

GET /stats             — overall KPIs, per-topic mastery, per-persona performance
GET /feedback/summary  — feedback totals, breakdown by persona/topic, recent notes
"""
from datetime import datetime

from fastapi import APIRouter
from learngram_shared.db.pool import get_pool

from ..models import (
    FeedbackCommentItem,
    FeedbackPersonaSummary,
    FeedbackSummaryResponse,
    FeedbackTopicSummary,
    PersonaStats,
    StatsResponse,
    TopicProgress,
)
from .feed import MIN_FEED_QUALITY

router = APIRouter()


def _approval_rate(upvotes: int, total: int) -> float:
    return round(upvotes / total, 4) if total > 0 else 0.0


def _iso_timestamp(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


@router.get("/stats", response_model=StatsResponse)
def get_stats() -> StatsResponse:
    pool = get_pool()
    with pool.connection() as conn:
        overview = conn.execute(
            """
            SELECT
                (SELECT count(*) FROM nodes) AS total_nodes,
                (SELECT count(*) FROM cards WHERE quality_score >= %s) AS total_cards,
                (SELECT count(DISTINCT node_id) FROM interactions
                 WHERE node_id IS NOT NULL AND event_type != 'not_interested') AS explored_nodes,
                (SELECT count(DISTINCT card_id) FROM interactions
                 WHERE card_id IS NOT NULL AND event_type = 'save') AS saved_cards,
                (SELECT count(*) FROM card_feedback) AS total_feedback,
                (SELECT count(*) FROM card_feedback WHERE rating = 'up') AS upvotes,
                (SELECT count(*) FROM card_feedback WHERE rating = 'down') AS downvotes
            """,
            (MIN_FEED_QUALITY,),
        ).fetchone()

        total_nodes = int(overview[0] or 0) if overview else 0
        total_cards = int(overview[1] or 0) if overview else 0
        explored_nodes = int(overview[2] or 0) if overview else 0
        saved_cards = int(overview[3] or 0) if overview else 0
        total_feedback = int(overview[4] or 0) if overview else 0
        upvotes = int(overview[5] or 0) if overview else 0
        downvotes = int(overview[6] or 0) if overview else 0

        topic_rows = conn.execute(
            """
            WITH explored AS (
                SELECT DISTINCT node_id
                FROM interactions
                WHERE node_id IS NOT NULL AND event_type != 'not_interested'
            ),
            saved AS (
                SELECT DISTINCT card_id
                FROM interactions
                WHERE card_id IS NOT NULL AND event_type = 'save'
            )
            SELECT
                n.topic,
                count(DISTINCT n.id) AS total_nodes,
                count(DISTINCT e.node_id) AS explored_nodes,
                count(DISTINCT c.id) AS cards,
                count(DISTINCT s.card_id) AS saved_cards,
                COALESCE(AVG(c.quality_score), 0.0) AS avg_quality
            FROM nodes n
            LEFT JOIN explored e ON e.node_id = n.id
            LEFT JOIN cards c ON c.node_id = n.id AND c.quality_score >= %s
            LEFT JOIN saved s ON s.card_id = c.id
            WHERE n.topic IS NOT NULL
            GROUP BY n.topic
            ORDER BY cards DESC, total_nodes DESC, n.topic ASC
            """,
            (MIN_FEED_QUALITY,),
        ).fetchall()

        topics = [
            TopicProgress(
                topic=r[0],
                total_nodes=int(r[1] or 0),
                explored_nodes=int(r[2] or 0),
                cards=int(r[3] or 0),
                saved_cards=int(r[4] or 0),
                avg_quality=round(float(r[5] or 0.0), 3),
            )
            for r in topic_rows
        ]

        persona_rows = conn.execute(
            """
            WITH fb_by_persona AS (
                SELECT c.persona_id,
                       count(*) FILTER (WHERE cf.rating = 'up') AS upvotes,
                       count(*) FILTER (WHERE cf.rating = 'down') AS downvotes
                FROM card_feedback cf
                JOIN cards c ON c.id = cf.card_id
                WHERE c.persona_id IS NOT NULL
                GROUP BY c.persona_id
            )
            SELECT
                p.slug,
                p.display_name,
                p.accent_color,
                count(c.id) AS post_count,
                COALESCE(fb.upvotes, 0) AS upvotes,
                COALESCE(fb.downvotes, 0) AS downvotes
            FROM personas p
            LEFT JOIN cards c ON c.persona_id = p.id AND c.quality_score >= %s
            LEFT JOIN fb_by_persona fb ON fb.persona_id = p.id
            GROUP BY p.id, fb.upvotes, fb.downvotes
            ORDER BY post_count DESC, p.slug ASC
            """,
            (MIN_FEED_QUALITY,),
        ).fetchall()

        personas = []
        for r in persona_rows:
            p_up = int(r[4] or 0)
            p_down = int(r[5] or 0)
            personas.append(
                PersonaStats(
                    handle=r[0],
                    display_name=r[1],
                    avatar_color=r[2],
                    post_count=int(r[3] or 0),
                    upvotes=p_up,
                    downvotes=p_down,
                    approval_rate=_approval_rate(p_up, p_up + p_down),
                )
            )

    return StatsResponse(
        total_nodes=total_nodes,
        total_cards=total_cards,
        explored_nodes=explored_nodes,
        saved_cards=saved_cards,
        total_feedback=total_feedback,
        upvotes=upvotes,
        downvotes=downvotes,
        approval_rate=_approval_rate(upvotes, total_feedback),
        topics=topics,
        personas=personas,
    )


@router.get("/feedback/summary", response_model=FeedbackSummaryResponse)
def get_feedback_summary() -> FeedbackSummaryResponse:
    pool = get_pool()
    with pool.connection() as conn:
        totals = conn.execute(
            """
            SELECT
                count(*) AS total,
                count(*) FILTER (WHERE rating = 'up') AS upvotes,
                count(*) FILTER (WHERE rating = 'down') AS downvotes
            FROM card_feedback
            """
        ).fetchone()

        total = int(totals[0] or 0) if totals else 0
        upvotes = int(totals[1] or 0) if totals else 0
        downvotes = int(totals[2] or 0) if totals else 0

        persona_rows = conn.execute(
            """
            SELECT
                p.slug,
                p.display_name,
                p.accent_color,
                count(cf.id) AS total,
                count(cf.id) FILTER (WHERE cf.rating = 'up') AS upvotes,
                count(cf.id) FILTER (WHERE cf.rating = 'down') AS downvotes
            FROM card_feedback cf
            JOIN cards c ON c.id = cf.card_id
            JOIN personas p ON p.id = c.persona_id
            GROUP BY p.id
            ORDER BY total DESC, p.slug ASC
            """
        ).fetchall()

        by_persona = [
            FeedbackPersonaSummary(
                handle=r[0],
                display_name=r[1],
                avatar_color=r[2],
                total=int(r[3] or 0),
                upvotes=int(r[4] or 0),
                downvotes=int(r[5] or 0),
                approval_rate=_approval_rate(int(r[4] or 0), int(r[3] or 0)),
            )
            for r in persona_rows
        ]

        topic_rows = conn.execute(
            """
            SELECT
                n.topic,
                count(cf.id) AS total,
                count(cf.id) FILTER (WHERE cf.rating = 'up') AS upvotes,
                count(cf.id) FILTER (WHERE cf.rating = 'down') AS downvotes
            FROM card_feedback cf
            JOIN cards c ON c.id = cf.card_id
            JOIN nodes n ON n.id = COALESCE(cf.node_id, c.node_id)
            WHERE n.topic IS NOT NULL
            GROUP BY n.topic
            ORDER BY total DESC, n.topic ASC
            """
        ).fetchall()

        by_topic = [
            FeedbackTopicSummary(
                topic=r[0],
                total=int(r[1] or 0),
                upvotes=int(r[2] or 0),
                downvotes=int(r[3] or 0),
                approval_rate=_approval_rate(int(r[2] or 0), int(r[1] or 0)),
            )
            for r in topic_rows
        ]

        comment_rows = conn.execute(
            """
            SELECT
                cf.card_id,
                n.name,
                n.slug,
                p.slug,
                cf.rating,
                cf.comment,
                cf.created_at
            FROM card_feedback cf
            JOIN cards c ON c.id = cf.card_id
            JOIN nodes n ON n.id = COALESCE(cf.node_id, c.node_id)
            LEFT JOIN personas p ON p.id = c.persona_id
            WHERE cf.comment IS NOT NULL AND btrim(cf.comment) <> ''
            ORDER BY cf.created_at DESC
            LIMIT 20
            """
        ).fetchall()

        recent_comments = [
            FeedbackCommentItem(
                card_id=str(r[0]),
                node_name=r[1],
                node_slug=r[2],
                persona_handle=r[3],
                rating=r[4],
                comment=r[5],
                created_at=_iso_timestamp(r[6]),
            )
            for r in comment_rows
        ]

    return FeedbackSummaryResponse(
        total=total,
        upvotes=upvotes,
        downvotes=downvotes,
        approval_rate=_approval_rate(upvotes, total),
        by_persona=by_persona,
        by_topic=by_topic,
        recent_comments=recent_comments,
    )
