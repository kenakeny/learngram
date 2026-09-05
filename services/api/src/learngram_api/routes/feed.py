import random
from typing import Literal

from fastapi import APIRouter, Query
from learngram_shared.db.pool import get_pool
from ..models import FeedCard, FeedResponse, Persona, TopicCount

router = APIRouter()

# Cards below this faithfulness score never reach the feed. The generation
# judge stores its 0.0-1.0 score in cards.quality_score; legacy cards that were
# generated before the judge existed sit at the old hardcoded 0.5, so this also
# retires them without deleting anything.
MIN_FEED_QUALITY = 0.6

CARD_HYDRATED_SELECT = """
    c.id,
    c.node_id,
    n.slug,
    n.topic,
    c.hook,
    c.body,
    c.format,
    c.post_style,
    p.slug,
    p.display_name,
    p.accent_color,
    p.avatar_emoji,
    n.name,
    EXISTS(
        SELECT 1 FROM interactions i_save
        WHERE i_save.card_id = c.id AND i_save.event_type = 'save'
    ) AS saved,
    (
        SELECT cf_last.rating FROM card_feedback cf_last
        WHERE cf_last.card_id = c.id
        ORDER BY cf_last.created_at DESC
        LIMIT 1
    ) AS user_rating,
    COALESCE((
        SELECT count(*) FROM card_feedback cf_up
        WHERE cf_up.card_id = c.id AND cf_up.rating = 'up'
    ), 0) AS upvotes,
    COALESCE((
        SELECT count(*) FROM card_feedback cf_dn
        WHERE cf_dn.card_id = c.id AND cf_dn.rating = 'down'
    ), 0) AS downvotes
"""


def row_to_feed_card(r) -> FeedCard:
    return FeedCard(
        id=str(r[0]),
        node_id=str(r[1]),
        node_slug=r[2],
        topic=r[3],
        hook=r[4],
        body=r[5],
        format=r[6],
        post_style=r[7],
        persona_slug=r[8],
        persona_name=r[9],
        persona_color=r[10],
        persona_emoji=r[11],
        concept_name=r[12],
        saved=bool(r[13]),
        user_rating=r[14],
        upvotes=int(r[15] or 0),
        downvotes=int(r[16] or 0),
    )


@router.get("/feed", response_model=FeedResponse)
def get_feed(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    seed: int = Query(default=0),
    sort: Literal["ranked", "recent", "random"] = Query(default="ranked"),
    topic: str | None = Query(default=None),
    persona: str | None = Query(default=None),
    post_style: str | None = Query(default=None),
    saved: bool = Query(default=False),
) -> FeedResponse:
    pool = get_pool()
    with pool.connection() as conn:
        # Phase 1: check if cards table has rows; fall back to nodes
        card_count = conn.execute("SELECT count(*) FROM cards").fetchone()[0]

        if card_count > 0:
            # Once persona posts exist, the feed IS the accounts feed.
            has_persona = conn.execute(
                "SELECT EXISTS(SELECT 1 FROM cards WHERE persona_id IS NOT NULL)"
            ).fetchone()[0]

            where_clauses = ["c.quality_score >= %s"]
            filter_params: list = [MIN_FEED_QUALITY]

            if has_persona:
                where_clauses.append("c.persona_id IS NOT NULL")
            if topic is not None:
                where_clauses.append("n.topic = %s")
                filter_params.append(topic)
            if persona is not None:
                where_clauses.append("p.slug = %s")
                filter_params.append(persona)
            if post_style is not None:
                where_clauses.append("c.post_style = %s")
                filter_params.append(post_style)
            if saved:
                where_clauses.append(
                    "EXISTS(SELECT 1 FROM interactions i_f "
                    "WHERE i_f.card_id = c.id AND i_f.event_type = 'save')"
                )

            where_sql = " AND ".join(where_clauses)

            order_params: list = []
            if sort == "recent":
                order_sql = "ORDER BY c.created_at DESC, c.id DESC"
                select_sql = f"""
                    SELECT {CARD_HYDRATED_SELECT},
                           COUNT(*) OVER() AS total_count
                    FROM cards c
                    JOIN nodes n ON n.id = c.node_id
                    LEFT JOIN personas p ON p.id = c.persona_id
                    WHERE {where_sql}
                    {order_sql}
                    LIMIT %s OFFSET %s
                """
            elif sort == "random":
                if seed != 0:
                    order_sql = "ORDER BY md5(c.id::text || %s), c.id"
                    order_params.append(str(seed))
                else:
                    order_sql = "ORDER BY random(), c.id"
                select_sql = f"""
                    SELECT {CARD_HYDRATED_SELECT},
                           COUNT(*) OVER() AS total_count
                    FROM cards c
                    JOIN nodes n ON n.id = c.node_id
                    LEFT JOIN personas p ON p.id = c.persona_id
                    WHERE {where_sql}
                    {order_sql}
                    LIMIT %s OFFSET %s
                """
            else:
                # sort == "ranked": combine quality_score, net feedback,
                # saved/go_deeper node & topic affinity, and not_interested penalty,
                # with a deterministic tie-breaker (c.created_at DESC, c.id DESC)
                # so offset pagination never duplicates or skips rows.
                select_sql = f"""
                    WITH engaged_nodes AS (
                        SELECT DISTINCT node_id
                        FROM interactions
                        WHERE node_id IS NOT NULL
                          AND event_type IN ('save', 'go_deeper')
                    ),
                    engaged_topics AS (
                        SELECT DISTINCT n_e.topic
                        FROM interactions i_e
                        JOIN nodes n_e ON n_e.id = i_e.node_id
                        WHERE i_e.event_type IN ('save', 'go_deeper')
                    ),
                    fb_agg AS (
                        SELECT card_id,
                               count(*) FILTER (WHERE rating = 'up') AS up_cnt,
                               count(*) FILTER (WHERE rating = 'down') AS down_cnt
                        FROM card_feedback
                        GROUP BY card_id
                    ),
                    not_int AS (
                        SELECT DISTINCT card_id
                        FROM interactions
                        WHERE card_id IS NOT NULL AND event_type = 'not_interested'
                    )
                    SELECT {CARD_HYDRATED_SELECT},
                           COUNT(*) OVER() AS total_count
                    FROM cards c
                    JOIN nodes n ON n.id = c.node_id
                    LEFT JOIN personas p ON p.id = c.persona_id
                    LEFT JOIN fb_agg fb ON fb.card_id = c.id
                    LEFT JOIN engaged_nodes en ON en.node_id = c.node_id
                    LEFT JOIN engaged_topics et ON et.topic = n.topic
                    LEFT JOIN not_int ni ON ni.card_id = c.id
                    WHERE {where_sql}
                    ORDER BY (
                        COALESCE(c.quality_score, 0.0) * 2.0
                        + (COALESCE(fb.up_cnt, 0) - COALESCE(fb.down_cnt, 0)) * 0.5
                        + CASE WHEN en.node_id IS NOT NULL THEN 0.8 ELSE 0.0 END
                        + CASE WHEN et.topic IS NOT NULL THEN 0.4 ELSE 0.0 END
                        - CASE WHEN ni.card_id IS NOT NULL THEN 3.0 ELSE 0.0 END
                    ) DESC,
                    c.created_at DESC,
                    c.id DESC
                    LIMIT %s OFFSET %s
                """

            rows = conn.execute(
                select_sql,
                [*filter_params, *order_params, limit, offset],
            ).fetchall()
            cards = [row_to_feed_card(r) for r in rows]
            if rows:
                total = int(rows[0][17])
            elif offset > 0:
                total = int(
                    conn.execute(
                        f"""
                        SELECT count(*)
                        FROM cards c
                        JOIN nodes n ON n.id = c.node_id
                        LEFT JOIN personas p ON p.id = c.persona_id
                        WHERE {where_sql}
                        """,
                        filter_params,
                    ).fetchone()[0]
                )
            else:
                total = 0
        else:
            if saved:
                return FeedResponse(
                    items=[],
                    cards=[],
                    next_offset=None,
                    has_more=False,
                    total=0,
                    seed=seed,
                )

            # Phase 1 placeholder: project nodes as cards
            rows = conn.execute(
                """
                SELECT id, slug, topic, name, short_description
                FROM nodes
                WHERE (%s::text IS NULL OR topic = %s)
                ORDER BY created_at DESC, id DESC
                """,
                (topic, topic),
            ).fetchall()

            total = len(rows)
            if sort == "random":
                rng = random.Random(seed if seed != 0 else None)
                rng.shuffle(rows)
            rows = rows[offset : offset + limit]

            cards = [
                FeedCard(
                    id=str(r[0]),
                    node_id=str(r[0]),
                    node_slug=r[1],
                    topic=r[2],
                    hook=r[3],
                    body=r[4],
                    format="pattern",
                    concept_name=r[3],
                )
                for r in rows
            ]

    has_more = (offset + len(cards)) < total
    next_offset = (offset + len(cards)) if has_more else None
    return FeedResponse(
        items=cards,
        cards=cards,
        next_offset=next_offset,
        has_more=has_more,
        total=total,
        seed=seed,
    )


@router.get("/topics", response_model=list[TopicCount])
def get_topics() -> list[TopicCount]:
    pool = get_pool()
    with pool.connection() as conn:
        has_persona = conn.execute(
            "SELECT EXISTS(SELECT 1 FROM cards WHERE persona_id IS NOT NULL)"
        ).fetchone()[0]
        persona_filter = "AND c.persona_id IS NOT NULL" if has_persona else ""
        rows = conn.execute(
            f"""
            SELECT n.topic,
                   count(DISTINCT c.id) AS cards,
                   count(DISTINCT n.id) AS nodes
            FROM nodes n
            LEFT JOIN cards c
              ON c.node_id = n.id
             AND c.quality_score >= %s
             {persona_filter}
            WHERE n.topic IS NOT NULL
            GROUP BY n.topic
            ORDER BY cards DESC, nodes DESC
            """,
            (MIN_FEED_QUALITY,),
        ).fetchall()

    return [TopicCount(topic=r[0], cards=r[1], nodes=r[2]) for r in rows]


@router.get("/personas", response_model=list[Persona])
def get_personas() -> list[Persona]:
    pool = get_pool()
    with pool.connection() as conn:
        rows = conn.execute(
            """
            SELECT p.id, p.slug, p.display_name, p.bio, p.post_style,
                   p.accent_color, p.avatar_emoji, count(c.id) AS posts
            FROM personas p
            LEFT JOIN cards c
              ON c.persona_id = p.id
             AND c.quality_score >= %s
            GROUP BY p.id
            ORDER BY posts DESC, p.slug
            """,
            (MIN_FEED_QUALITY,),
        ).fetchall()
    return [
        Persona(
            id=str(r[0]),
            slug=r[1],
            handle=r[1],
            display_name=r[2],
            bio=r[3],
            post_style=r[4],
            accent_color=r[5],
            avatar_color=r[5],
            avatar_emoji=r[6],
            posts=int(r[7]),
            post_count=int(r[7]),
        )
        for r in rows
    ]
