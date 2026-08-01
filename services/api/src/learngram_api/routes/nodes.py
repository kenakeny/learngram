"""Concept detail & rabbit-hole ("go deeper") graph traversal.

GET /nodes/{slug}  (accepts either node slug or UUID)
"""
from uuid import UUID

from fastapi import APIRouter, HTTPException

from learngram_shared.db.pool import get_pool

from ..models import (
    NeighborNode,
    NodeDetailResponse,
    NodeSummary,
    SourceDocument,
)
from .feed import CARD_HYDRATED_SELECT, MIN_FEED_QUALITY, row_to_feed_card

router = APIRouter()


def _is_uuid(value: str) -> bool:
    try:
        UUID(value)
        return True
    except ValueError:
        return False


def _classify_neighbor(
    neighbor: NeighborNode, current_depth: int
) -> str:
    rel = neighbor.relationship_type
    direction = neighbor.direction

    if (direction == "incoming" and rel == "prerequisite_of") or (
        direction == "outgoing" and rel in ("evolved_from", "example_of")
    ):
        return "prerequisites"

    if (
        (direction == "outgoing" and rel == "prerequisite_of")
        or (direction == "incoming" and rel in ("evolved_from", "example_of"))
        or (
            direction == "incoming"
            and rel == "used_in"
            and neighbor.depth_level >= current_depth
        )
    ):
        return "next_concepts"

    return "related"


@router.get("/nodes/{slug}", response_model=NodeDetailResponse)
def get_node_detail(slug: str) -> NodeDetailResponse:
    pool = get_pool()
    with pool.connection() as conn:
        if _is_uuid(slug):
            node_row = conn.execute(
                """
                SELECT id, name, slug, short_description, topic, depth_level
                FROM nodes
                WHERE id = %s OR slug = %s
                LIMIT 1
                """,
                (slug, slug),
            ).fetchone()
        else:
            node_row = conn.execute(
                """
                SELECT id, name, slug, short_description, topic, depth_level
                FROM nodes
                WHERE slug = %s
                LIMIT 1
                """,
                (slug,),
            ).fetchone()

        if not node_row:
            raise HTTPException(status_code=404, detail="node not found")

        node = NodeSummary(
            id=str(node_row[0]),
            name=node_row[1],
            slug=node_row[2],
            short_description=node_row[3],
            topic=node_row[4],
            depth_level=int(node_row[5]),
        )

        # Fetch all adjacent nodes (both outgoing and incoming edges)
        edge_rows = conn.execute(
            """
            SELECT n.id, n.slug, n.name, n.topic, n.short_description, n.depth_level,
                   e.relationship_type, e.weight, 'outgoing' AS direction
            FROM edges e
            JOIN nodes n ON n.id = e.to_node_id
            WHERE e.from_node_id = %s
            UNION ALL
            SELECT n.id, n.slug, n.name, n.topic, n.short_description, n.depth_level,
                   e.relationship_type, e.weight, 'incoming' AS direction
            FROM edges e
            JOIN nodes n ON n.id = e.from_node_id
            WHERE e.to_node_id = %s
            """,
            (node.id, node.id),
        ).fetchall()

        prerequisites: list[NeighborNode] = []
        next_concepts: list[NeighborNode] = []
        related: list[NeighborNode] = []
        buckets = {
            "prerequisites": prerequisites,
            "next_concepts": next_concepts,
            "related": related,
        }

        for r in edge_rows:
            neighbor = NeighborNode(
                id=str(r[0]),
                slug=r[1],
                name=r[2],
                topic=r[3],
                short_description=r[4],
                depth_level=int(r[5]),
                relationship_type=r[6],
                weight=float(r[7]),
                direction=r[8],
            )
            buckets[_classify_neighbor(neighbor, node.depth_level)].append(neighbor)

        for bucket in buckets.values():
            bucket.sort(key=lambda item: (-item.weight, item.depth_level, item.name))

        # Fetch quality-passing cards for this node (persona posts prioritized)
        card_rows = conn.execute(
            f"""
            SELECT {CARD_HYDRATED_SELECT}
            FROM cards c
            JOIN nodes n ON n.id = c.node_id
            LEFT JOIN personas p ON p.id = c.persona_id
            WHERE c.node_id = %s
              AND c.quality_score >= %s
            ORDER BY (c.persona_id IS NOT NULL) DESC,
                     c.quality_score DESC,
                     c.created_at DESC,
                     c.id DESC
            """,
            (node.id, MIN_FEED_QUALITY),
        ).fetchall()
        cards = [row_to_feed_card(r) for r in card_rows]

        # Fetch linked source documents
        source_rows = conn.execute(
            """
            SELECT d.id, d.title, d.source_url, d.source_type, sl.relevance_score
            FROM source_links sl
            JOIN documents d ON d.id = sl.document_id
            WHERE sl.node_id = %s
            ORDER BY sl.relevance_score DESC, d.title
            """,
            (node.id,),
        ).fetchall()
        sources = [
            SourceDocument(
                id=str(r[0]),
                title=r[1],
                source_url=r[2],
                source_type=r[3],
                relevance_score=float(r[4]),
            )
            for r in source_rows
        ]

    return NodeDetailResponse(
        node=node,
        prerequisites=prerequisites,
        next_concepts=next_concepts,
        related=related,
        cards=cards,
        sources=sources,
    )
