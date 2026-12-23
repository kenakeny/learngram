from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from learngram_shared.config import settings
from learngram_shared.db.pool import get_pool, close_pool
from .routes.health import router as health_router
from .routes.feed import router as feed_router
from .routes.graph import router as graph_router
from .routes.ingest import router as ingest_router
from .routes.feedback import router as feedback_router
from .routes.interactions import router as interactions_router
from .routes.nodes import router as nodes_router
from .routes.search import router as search_router
from .routes.stats import router as stats_router
from .routes.quiz import router as quiz_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_pool()  # open on startup
    yield
    close_pool()


def _parse_cors_origins() -> list[str]:
    raw = getattr(settings, "cors_origins", "http://localhost:3000")
    if isinstance(raw, (list, tuple)):
        return [str(o).strip() for o in raw if str(o).strip()]
    origins = [o.strip() for o in str(raw).split(",") if o.strip()]
    return origins or ["http://localhost:3000"]


app = FastAPI(title="learngram API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_parse_cors_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(feed_router)
app.include_router(graph_router)
app.include_router(ingest_router)
app.include_router(feedback_router)
app.include_router(interactions_router)
app.include_router(nodes_router)
app.include_router(search_router)
app.include_router(stats_router)
app.include_router(quiz_router)
