from fastapi import APIRouter
from fastapi.responses import JSONResponse
from learngram_shared.db.pool import get_pool

router = APIRouter()


@router.get("/health")
def health():
    try:
        pool = get_pool()
        with pool.connection() as conn:
            conn.execute("SELECT 1")
        return {"status": "ok", "db": True}
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "db": False},
        )
