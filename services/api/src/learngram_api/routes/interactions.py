"""User interaction events and card bookmarks (save toggle).

POST /interactions           log view / linger / save / not_interested / go_deeper
POST /cards/{card_id}/save   toggle a 'save' interaction for a card
"""
from uuid import UUID

from fastapi import APIRouter, HTTPException

from learngram_shared.db.pool import get_pool

from ..models import InteractionRequest, InteractionResponse, SaveToggleResponse

router = APIRouter()


@router.post("/interactions", response_model=InteractionResponse)
def create_interaction(req: InteractionRequest) -> InteractionResponse:
    pool = get_pool()
    node_id_str = str(req.node_id)
    card_id_str = str(req.card_id) if req.card_id else None
    dwell = req.dwell_ms if req.dwell_ms is not None else req.linger_ms

    with pool.connection() as conn:
        node = conn.execute(
            "SELECT id FROM nodes WHERE id = %s", (node_id_str,)
        ).fetchone()
        if not node:
            raise HTTPException(status_code=404, detail="node not found")

        if card_id_str is not None:
            card = conn.execute(
                "SELECT id FROM cards WHERE id = %s", (card_id_str,)
            ).fetchone()
            if not card:
                raise HTTPException(status_code=404, detail="card not found")

        row = conn.execute(
            """
            INSERT INTO interactions (card_id, node_id, event_type, linger_ms)
            VALUES (%s, %s, %s, %s)
            RETURNING id
            """,
            (card_id_str, node_id_str, req.event_type, dwell),
        ).fetchone()

    return InteractionResponse(
        id=str(row[0]),
        node_id=node_id_str,
        card_id=card_id_str,
        event_type=req.event_type,
        dwell_ms=dwell,
    )


@router.post("/cards/{card_id}/save", response_model=SaveToggleResponse)
def toggle_save_card(card_id: UUID) -> SaveToggleResponse:
    pool = get_pool()
    card_id_str = str(card_id)

    with pool.connection() as conn:
        card = conn.execute(
            "SELECT node_id FROM cards WHERE id = %s", (card_id_str,)
        ).fetchone()
        if not card:
            raise HTTPException(status_code=404, detail="card not found")
        node_id = card[0]

        existing = conn.execute(
            """
            SELECT id FROM interactions
            WHERE card_id = %s AND event_type = 'save'
            LIMIT 1
            """,
            (card_id_str,),
        ).fetchone()

        if existing:
            conn.execute(
                "DELETE FROM interactions WHERE card_id = %s AND event_type = 'save'",
                (card_id_str,),
            )
            saved = False
        else:
            conn.execute(
                """
                INSERT INTO interactions (card_id, node_id, event_type)
                VALUES (%s, %s, 'save')
                """,
                (card_id_str, node_id),
            )
            saved = True

    return SaveToggleResponse(card_id=card_id_str, saved=saved)
