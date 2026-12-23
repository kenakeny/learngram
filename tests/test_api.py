"""Comprehensive API tests using FastAPI TestClient with a mocked DB pool."""
from contextlib import contextmanager
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from learngram_api.main import app
from learngram_api.routes import (
    feed as feed_route,
    feedback as feedback_route,
    graph as graph_route,
    health as health_route,
    ingest as ingest_route,
    interactions as interactions_route,
    nodes as nodes_route,
    quiz as quiz_route,
    search as search_route,
    stats as stats_route,
)


class FakeCursor:
    def __init__(self, rows: list[tuple[Any, ...]] | None = None):
        self._rows = rows if rows is not None else []

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class FakeConn:
    def __init__(self, responses: list[list[tuple[Any, ...]]]):
        self._responses = list(responses)
        self.executed: list[tuple[str, Any]] = []

    def execute(self, sql: str, params: Any = None) -> FakeCursor:
        self.executed.append((sql, params))
        if not self._responses:
            return FakeCursor([])
        return FakeCursor(self._responses.pop(0))


class FakePool:
    def __init__(self, conn: FakeConn | None = None, error: Exception | None = None):
        self.conn = conn or FakeConn([])
        self.error = error

    @contextmanager
    def connection(self):
        if self.error is not None:
            raise self.error
        yield self.conn


def _patch_all_pools(monkeypatch, pool: FakePool) -> None:
    for mod in (
        health_route,
        feed_route,
        feedback_route,
        graph_route,
        ingest_route,
        interactions_route,
        nodes_route,
        quiz_route,
        search_route,
        stats_route,
    ):
        monkeypatch.setattr(mod, "get_pool", lambda _p=pool: _p)


def _sample_card_row(
    card_id: str | None = None,
    node_id: str | None = None,
    slug: str = "raft",
    topic: str = "distributed-systems",
    saved: bool = False,
    user_rating: str | None = None,
    upvotes: int = 2,
    downvotes: int = 0,
) -> tuple[Any, ...]:
    return (
        card_id or str(uuid4()),
        node_id or str(uuid4()),
        slug,
        topic,
        "Raft is just leader election + log replication.",
        "Stop mystifying consensus.",
        "pattern",
        "rant",
        "exhausted-senior",
        "Marcus",
        "#8a94a6",
        "😮‍💨",
        "Raft",
        saved,
        user_rating,
        upvotes,
        downvotes,
    )


@pytest.fixture
def client(monkeypatch):
    # Prevent lifespan from opening a real Postgres connection during tests
    monkeypatch.setattr("learngram_api.main.get_pool", lambda: FakePool())
    monkeypatch.setattr("learngram_api.main.close_pool", lambda: None)
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------
def test_health_ok(client, monkeypatch):
    pool = FakePool(FakeConn([[(1,)]]))
    _patch_all_pools(monkeypatch, pool)
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "db": True}


def test_health_degraded_returns_503(client, monkeypatch):
    pool = FakePool(error=RuntimeError("db down"))
    _patch_all_pools(monkeypatch, pool)
    res = client.get("/health")
    assert res.status_code == 503
    assert res.json() == {"status": "degraded", "db": False}


# ---------------------------------------------------------------------------
# Feed, Topics, Personas
# ---------------------------------------------------------------------------
def test_feed_ranked_and_pagination(client, monkeypatch):
    c1 = (*_sample_card_row(saved=True, user_rating="up", upvotes=5, downvotes=1), 5)
    c2 = (*_sample_card_row(slug="paxos", saved=False, user_rating=None, upvotes=1, downvotes=0), 5)
    conn = FakeConn([
        [(10,)],          # card_count
        [(True,)],        # has_persona
        [c1, c2],         # page rows with COUNT(*) OVER() total_count
    ])
    _patch_all_pools(monkeypatch, FakePool(conn))

    res = client.get("/feed?limit=2&offset=0&sort=ranked&topic=distributed-systems")
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 5
    assert body["has_more"] is True
    assert body["next_offset"] == 2
    assert len(body["items"]) == 2
    assert body["cards"] == body["items"]
    assert body["items"][0]["saved"] is True
    assert body["items"][0]["user_rating"] == "up"
    assert body["items"][0]["upvotes"] == 5
    assert body["items"][0]["downvotes"] == 1
    # Verify single-query COUNT(*) OVER() + ranked CTEs + deterministic tie-breaker
    assert len(conn.executed) == 3
    main_sql = conn.executed[2][0]
    assert "COUNT(*) OVER()" in main_sql
    assert "engaged_nodes" in main_sql
    assert "not_int" in main_sql
    assert "c.id DESC" in main_sql


def test_feed_recent_and_seeded_random(client, monkeypatch):
    c1 = (*_sample_card_row(), 1)
    # recent
    conn_recent = FakeConn([[(1,)], [(True,)], [c1]])
    _patch_all_pools(monkeypatch, FakePool(conn_recent))
    res = client.get("/feed?sort=recent&limit=10&offset=0")
    assert res.status_code == 200
    assert res.json()["has_more"] is False
    assert res.json()["next_offset"] is None
    assert len(conn_recent.executed) == 3
    assert "COUNT(*) OVER()" in conn_recent.executed[2][0]
    assert "ORDER BY c.created_at DESC, c.id DESC" in conn_recent.executed[2][0]

    # random with seed
    conn_rand = FakeConn([[(1,)], [(True,)], [c1]])
    _patch_all_pools(monkeypatch, FakePool(conn_rand))
    res = client.get("/feed?sort=random&seed=42&limit=10&offset=0")
    assert res.status_code == 200
    assert res.json()["seed"] == 42
    assert len(conn_rand.executed) == 3
    assert "COUNT(*) OVER()" in conn_rand.executed[2][0]
    assert "md5(c.id::text || %s)" in conn_rand.executed[2][0]
    assert "42" in conn_rand.executed[2][1]


def test_feed_saved_filter_and_empty_fallback(client, monkeypatch):
    c1 = (*_sample_card_row(saved=True), 1)
    conn = FakeConn([[(5,)], [(True,)], [c1]])
    _patch_all_pools(monkeypatch, FakePool(conn))
    res = client.get("/feed?saved=true&post_style=rant")
    assert res.status_code == 200
    assert len(res.json()["items"]) == 1
    assert "event_type = 'save'" in conn.executed[2][0]
    assert "c.post_style = %s" in conn.executed[2][0]

    # Empty cards table + saved=true -> empty response
    conn_empty = FakeConn([[(0,)]])
    _patch_all_pools(monkeypatch, FakePool(conn_empty))
    res = client.get("/feed?saved=true")
    assert res.status_code == 200
    assert res.json()["items"] == []
    assert res.json()["total"] == 0


def test_topics_and_personas(client, monkeypatch):
    conn_topics = FakeConn([
        [(True,)],  # has_persona
        [("caching", 4, 4), ("networking", 2, 7)],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn_topics))
    res = client.get("/topics")
    assert res.status_code == 200
    assert res.json() == [
        {"topic": "caching", "cards": 4, "nodes": 4},
        {"topic": "networking", "cards": 2, "nodes": 7},
    ]
    assert "c.persona_id IS NOT NULL" in conn_topics.executed[1][0]

    pid = str(uuid4())
    conn_personas = FakeConn([
        [(pid, "exhausted-senior", "Marcus", "tired", "rant", "#8a94a6", "😮‍💨", 12)]
    ])
    _patch_all_pools(monkeypatch, FakePool(conn_personas))
    res = client.get("/personas")
    assert res.status_code == 200
    p = res.json()[0]
    assert p["id"] == pid
    assert p["slug"] == "exhausted-senior"
    assert p["handle"] == "exhausted-senior"
    assert p["avatar_color"] == "#8a94a6"
    assert p["posts"] == 12
    assert p["post_count"] == 12
    assert "c.quality_score >= %s" in conn_personas.executed[0][0]


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------
def test_feedback_validation_and_creation(client, monkeypatch):
    # Invalid UUID -> 422 (not 500)
    res = client.post("/feedback", json={"card_id": "not-a-uuid", "rating": "up"})
    assert res.status_code == 422

    # Card not found -> 404
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[]])))
    res = client.post("/feedback", json={"card_id": str(uuid4()), "rating": "up"})
    assert res.status_code == 404

    # Success -> 200
    card_id = str(uuid4())
    node_id = str(uuid4())
    fb_id = str(uuid4())
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[(node_id,)], [(fb_id,)]])))
    res = client.post("/feedback", json={"card_id": card_id, "rating": "down", "comment": "too vague"})
    assert res.status_code == 200
    assert res.json() == {
        "id": fb_id,
        "card_id": card_id,
        "node_id": node_id,
        "rating": "down",
    }


# ---------------------------------------------------------------------------
# Ingest
# ---------------------------------------------------------------------------
def test_ingest_validation_upload_and_listing(client, monkeypatch):
    # Unsupported extension -> 400
    res = client.post("/ingest", files={"file": ("evil.exe", b"MZ...", "application/octet-stream")})
    assert res.status_code == 400

    # Empty file -> 400
    res = client.post("/ingest", files={"file": ("notes.md", b"", "text/markdown")})
    assert res.status_code == 400

    # Oversized file -> 413
    monkeypatch.setattr(ingest_route, "MAX_UPLOAD_BYTES", 10)
    res = client.post("/ingest", files={"file": ("big.md", b"0123456789abcdef", "text/markdown")})
    assert res.status_code == 413

    # Valid upload -> 200 (stub background runner)
    monkeypatch.setattr(ingest_route, "MAX_UPLOAD_BYTES", 25 * 1024 * 1024)
    ran = []
    monkeypatch.setattr(ingest_route, "_run_job", lambda jid, fn, data: ran.append((jid, fn, len(data))))
    job_id = str(uuid4())
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[(job_id,)]])))
    res = client.post("/ingest", files={"file": ("notes.md", b"# Distributed Systems", "text/markdown")})
    assert res.status_code == 200
    assert res.json() == {"job_id": job_id, "filename": "notes.md"}
    assert ran == [(job_id, "notes.md", 21)]

    # GET /ingest list
    _patch_all_pools(
        monkeypatch,
        FakePool(FakeConn([[(job_id, "notes.md", "done", "done", "+2 concepts", 2, 4)]])),
    )
    res = client.get("/ingest")
    assert res.status_code == 200
    assert len(res.json()) == 1
    assert res.json()[0]["id"] == job_id

    # GET /ingest/{job_id} invalid UUID -> 422
    res = client.get("/ingest/not-a-uuid")
    assert res.status_code == 422

    # GET /ingest/{job_id} not found -> 404
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[]])))
    res = client.get(f"/ingest/{uuid4()}")
    assert res.status_code == 404


# ---------------------------------------------------------------------------
# Interactions & Save Toggle
# ---------------------------------------------------------------------------
def test_interactions_and_save_toggle(client, monkeypatch):
    # Invalid UUID -> 422
    res = client.post("/interactions", json={"node_id": "bad", "event_type": "go_deeper"})
    assert res.status_code == 422

    # Missing node -> 404
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[]])))
    res = client.post("/interactions", json={"node_id": str(uuid4()), "event_type": "go_deeper"})
    assert res.status_code == 404

    # Valid interaction -> 200
    node_id = str(uuid4())
    card_id = str(uuid4())
    inter_id = str(uuid4())
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[(node_id,)], [(card_id,)], [(inter_id,)]])))
    res = client.post(
        "/interactions",
        json={"node_id": node_id, "card_id": card_id, "event_type": "linger", "dwell_ms": 4200},
    )
    assert res.status_code == 200
    assert res.json() == {
        "id": inter_id,
        "node_id": node_id,
        "card_id": card_id,
        "event_type": "linger",
        "dwell_ms": 4200,
    }

    # Save toggle: invalid UUID -> 422
    res = client.post("/cards/bad-uuid/save")
    assert res.status_code == 422

    # Save toggle: not saved yet -> saved=True
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[(node_id,)], [], []])))
    res = client.post(f"/cards/{card_id}/save")
    assert res.status_code == 200
    assert res.json() == {"card_id": card_id, "saved": True}

    # Save toggle: already saved -> saved=False
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[(node_id,)], [(str(uuid4()),)], []])))
    res = client.post(f"/cards/{card_id}/save")
    assert res.status_code == 200
    assert res.json() == {"card_id": card_id, "saved": False}


# ---------------------------------------------------------------------------
# Rabbit Hole: GET /nodes/{slug}
# ---------------------------------------------------------------------------
def test_node_detail_classification_and_lookup(client, monkeypatch):
    # Not found -> 404
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[]])))
    res = client.get("/nodes/does-not-exist")
    assert res.status_code == 404

    node_id = str(uuid4())
    prereq_id = str(uuid4())
    next_id = str(uuid4())
    rel_id = str(uuid4())
    doc_id = str(uuid4())
    card_row = _sample_card_row(node_id=node_id, slug="raft", saved=True, user_rating="up")

    conn = FakeConn([
        # Node lookup
        [(node_id, "Raft", "raft", "Understandable consensus.", "distributed-systems", 4)],
        # Adjacent edges (outgoing + incoming)
        [
            # incoming prerequisite_of -> prerequisite
            (prereq_id, "consensus", "Consensus", "distributed-systems", "Agreement.", 3, "prerequisite_of", 1.0, "incoming"),
            # incoming example_of -> next_concept
            (next_id, "multi-raft", "Multi-Raft", "distributed-systems", "Sharded Raft.", 5, "example_of", 1.1, "incoming"),
            # outgoing alternative_to -> related
            (rel_id, "paxos", "Paxos", "distributed-systems", "Classic consensus.", 5, "alternative_to", 1.0, "outgoing"),
        ],
        # Cards for node
        [card_row],
        # Linked source documents
        [(doc_id, "Raft Paper", "https://raft.github.io/raft.pdf", "arxiv", 0.95)],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn))

    res = client.get("/nodes/raft")
    assert res.status_code == 200
    body = res.json()
    assert body["node"]["slug"] == "raft"
    assert [n["slug"] for n in body["prerequisites"]] == ["consensus"]
    assert [n["slug"] for n in body["next_concepts"]] == ["multi-raft"]
    assert [n["slug"] for n in body["related"]] == ["paxos"]
    assert len(body["cards"]) == 1
    assert body["cards"][0]["saved"] is True
    assert len(body["sources"]) == 1
    assert body["sources"][0]["title"] == "Raft Paper"

    # UUID lookup uses id = %s OR slug = %s
    conn_uuid = FakeConn([
        [(node_id, "Raft", "raft", "Understandable consensus.", "distributed-systems", 4)],
        [],
        [],
        [],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn_uuid))
    res = client.get(f"/nodes/{node_id}")
    assert res.status_code == 200
    assert "WHERE id = %s OR slug = %s" in conn_uuid.executed[0][0]


# ---------------------------------------------------------------------------
# Search & Graph
# ---------------------------------------------------------------------------
def test_search_empty_and_results(client, monkeypatch):
    conn_empty = FakeConn([])
    _patch_all_pools(monkeypatch, FakePool(conn_empty))
    res = client.get("/search?q=%20%20")
    assert res.status_code == 200
    assert res.json() == {"query": "  ", "nodes": [], "cards": []}
    assert conn_empty.executed == []

    node_id = str(uuid4())
    card_row = _sample_card_row(node_id=node_id, slug="caching", topic="caching")
    conn = FakeConn([
        [(node_id, "Caching", "caching", "Fast memory copies.", "caching", 1, 1.5)],
        [(True,)],  # has_persona
        [(*card_row, 0.9)],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn))
    res = client.get("/search?q=caching&topic=caching&limit=5")
    assert res.status_code == 200
    body = res.json()
    assert body["query"] == "caching"
    assert len(body["nodes"]) == 1
    assert body["nodes"][0]["slug"] == "caching"
    assert len(body["cards"]) == 1


def test_graph_topic_filter(client, monkeypatch):
    n1, n2 = str(uuid4()), str(uuid4())
    conn = FakeConn([
        [(n1, "Caching", "caching", "caching", 1), (n2, "Bloom Filter", "bloom-filter", "caching", 3)],
        [(n2, n1, "used_in", 0.8)],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn))
    res = client.get("/graph?topic=caching")
    assert res.status_code == 200
    body = res.json()
    assert len(body["nodes"]) == 2
    assert len(body["edges"]) == 1
    assert "WHERE topic = %s" in conn.executed[0][0]
    assert "WHERE nf.topic = %s AND nt.topic = %s" in conn.executed[1][0]


# ---------------------------------------------------------------------------
# Wave 2: Stats & Feedback Summary
# ---------------------------------------------------------------------------
def test_stats_endpoint(client, monkeypatch):
    conn = FakeConn([
        # Overview KPIs
        [(20, 45, 8, 5, 10, 8, 2)],
        # Topics breakdown
        [
            ("distributed-systems", 10, 5, 25, 3, 0.8421),
            ("caching", 10, 3, 20, 2, 0.75),
        ],
        # Personas breakdown
        [
            ("exhausted-senior", "Marcus", "#8a94a6", 20, 6, 1),
            ("10x-engineer", "Aria", "#5aa87a", 15, 2, 1),
        ],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn))

    res = client.get("/stats")
    assert res.status_code == 200
    body = res.json()
    assert body["total_nodes"] == 20
    assert body["total_cards"] == 45
    assert body["explored_nodes"] == 8
    assert body["saved_cards"] == 5
    assert body["total_feedback"] == 10
    assert body["upvotes"] == 8
    assert body["downvotes"] == 2
    assert body["approval_rate"] == 0.8
    assert len(body["topics"]) == 2
    assert body["topics"][0] == {
        "topic": "distributed-systems",
        "total_nodes": 10,
        "explored_nodes": 5,
        "cards": 25,
        "saved_cards": 3,
        "avg_quality": 0.842,
    }
    assert len(body["personas"]) == 2
    assert body["personas"][0] == {
        "handle": "exhausted-senior",
        "display_name": "Marcus",
        "avatar_color": "#8a94a6",
        "post_count": 20,
        "upvotes": 6,
        "downvotes": 1,
        "approval_rate": round(6 / 7, 4),
    }


def test_feedback_summary_endpoint(client, monkeypatch):
    card_id = str(uuid4())
    conn = FakeConn([
        # Totals
        [(5, 4, 1)],
        # By persona
        [("exhausted-senior", "Marcus", "#8a94a6", 5, 4, 1)],
        # By topic
        [("distributed-systems", 5, 4, 1)],
        # Recent comments
        [(card_id, "Raft", "raft", "exhausted-senior", "down", "needs concrete failure mode", "2026-12-05T18:00:00+00:00")],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn))

    res = client.get("/feedback/summary")
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 5
    assert body["upvotes"] == 4
    assert body["downvotes"] == 1
    assert body["approval_rate"] == 0.8
    assert body["by_persona"] == [
        {
            "handle": "exhausted-senior",
            "display_name": "Marcus",
            "avatar_color": "#8a94a6",
            "total": 5,
            "upvotes": 4,
            "downvotes": 1,
            "approval_rate": 0.8,
        }
    ]
    assert body["by_topic"] == [
        {
            "topic": "distributed-systems",
            "total": 5,
            "upvotes": 4,
            "downvotes": 1,
            "approval_rate": 0.8,
        }
    ]
    assert body["recent_comments"] == [
        {
            "card_id": card_id,
            "node_name": "Raft",
            "node_slug": "raft",
            "persona_handle": "exhausted-senior",
            "rating": "down",
            "comment": "needs concrete failure mode",
            "created_at": "2026-12-05T18:00:00+00:00",
        }
    ]


# ---------------------------------------------------------------------------
# Wave 2: URL Ingest & SSRF Guard
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "bad_url",
    [
        "ftp://example.com/file.txt",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://localhost/admin",
        "http://sub.localhost:8000/test",
        "http://127.0.0.1/secret",
        "http://[::1]/secret",
        "http://10.0.0.5/internal",
        "http://172.16.0.1/internal",
        "http://192.168.1.10/internal",
        "http://169.254.169.254/latest/meta-data/",
        "http://service.internal/api",
    ],
)
def test_ingest_url_ssrf_and_scheme_rejection(client, bad_url):
    res = client.post("/ingest/url", json={"url": bad_url})
    assert res.status_code == 400


def test_ingest_url_valid_submission(client, monkeypatch):
    ran = []
    monkeypatch.setattr(
        ingest_route,
        "_run_url_job",
        lambda jid, url, label: ran.append((jid, url, label)),
    )
    job_id = str(uuid4())
    _patch_all_pools(monkeypatch, FakePool(FakeConn([[(job_id,)]])))

    res = client.post(
        "/ingest/url",
        json={"url": "https://martinfowler.com/articles/patterns-of-distributed-systems/"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["id"] == job_id
    assert body["job_id"] == job_id
    assert body["filename"] == "martinfowler.com/articles/patterns-of-distributed-systems"
    assert body["status"] == "pending"
    assert ran == [
        (
            job_id,
            "https://martinfowler.com/articles/patterns-of-distributed-systems/",
            "martinfowler.com/articles/patterns-of-distributed-systems",
        )
    ]


# ---------------------------------------------------------------------------
# Wave 2: Hybrid Search & Graceful Fallback
# ---------------------------------------------------------------------------
def test_search_hybrid_with_embeddings_and_fallback(client, monkeypatch):
    node_id = str(uuid4())
    card_row = _sample_card_row(node_id=node_id, slug="raft", topic="distributed-systems")

    # 1) Hybrid mode with working embedding provider -> RRF SQL with pgvector
    class DummyEmbedder:
        def embed(self, texts: list[str], task: str = "document") -> list[list[float]]:
            assert task == "query"
            return [[0.1, 0.2, 0.3]]

    monkeypatch.setattr(search_route, "get_embedding_provider", lambda: DummyEmbedder())
    conn_hybrid = FakeConn([
        [(node_id, "Raft", "raft", "Consensus algorithm.", "distributed-systems", 4, 0.032)],
        [(True,)],  # has_persona
        [(*card_row, 0.031)],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn_hybrid))

    res = client.get("/search?q=consensus&mode=hybrid&limit=5")
    assert res.status_code == 200
    body = res.json()
    assert len(body["nodes"]) == 1
    assert len(body["cards"]) == 1
    assert "embedding <=> %s::vector" in conn_hybrid.executed[0][0]
    assert "FULL OUTER JOIN vec" in conn_hybrid.executed[0][0]
    assert "n.embedding <=> %s::vector" in conn_hybrid.executed[2][0]

    # 2) Hybrid mode when embedding provider fails -> graceful fallback to lexical
    def _broken_provider():
        raise RuntimeError("embedding service offline")

    monkeypatch.setattr(search_route, "get_embedding_provider", _broken_provider)
    conn_fallback = FakeConn([
        [(node_id, "Raft", "raft", "Consensus algorithm.", "distributed-systems", 4, 1.2)],
        [(True,)],  # has_persona
        [(*card_row, 0.8)],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn_fallback))

    res_fb = client.get("/search?q=consensus&mode=hybrid&limit=5")
    assert res_fb.status_code == 200
    body_fb = res_fb.json()
    assert len(body_fb["nodes"]) == 1
    assert len(body_fb["cards"]) == 1
    assert "embedding <=> %s::vector" not in conn_fallback.executed[0][0]
    assert "websearch_to_tsquery" in conn_fallback.executed[0][0]


# ---------------------------------------------------------------------------
# Active-recall quiz candidate selection (Agent Skill support)
# ---------------------------------------------------------------------------
def test_quiz_next_returns_grounded_candidates(client, monkeypatch):
    node_id = str(uuid4())
    prereq_id = str(uuid4())
    card_row = _sample_card_row(node_id=node_id, slug="raft", topic="distributed-systems", saved=True)

    conn = FakeConn([
        # 1. candidate nodes
        [(node_id, "Raft", "raft", "Consensus algorithm.", "distributed-systems", 3, 2, 1, 0, "2026-07-01T12:00:00", 5)],
        # 2. prerequisites
        [(prereq_id, "Replication", "replication", "Copying data across nodes.", "distributed-systems", 1)],
        # 3. cards
        [card_row],
        # 4. grounding chunks
        [("System Design Primer", "https://example.com/raft", "Raft elects a leader via majority quorum.")],
    ])
    _patch_all_pools(monkeypatch, FakePool(conn))

    res = client.get("/quiz/next?topic=distributed-systems&limit=2")
    assert res.status_code == 200
    body = res.json()
    assert body["total_candidates"] == 5
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["node"]["slug"] == "raft"
    assert "Saved concept" in item["reason"]
    assert item["saved_count"] == 2
    assert item["prerequisites"][0]["slug"] == "replication"
    assert len(item["cards"]) == 1
    assert item["grounding_chunks"][0]["document_title"] == "System Design Primer"


def test_quiz_next_empty(client, monkeypatch):
    conn = FakeConn([[]])
    _patch_all_pools(monkeypatch, FakePool(conn))

    res = client.get("/quiz/next")
    assert res.status_code == 200
    assert res.json() == {"items": [], "total_candidates": 0}


# ---------------------------------------------------------------------------
# URL fetch: DNS-resolution guard, per-hop redirect checks, size cap
# ---------------------------------------------------------------------------
import socket as _socket

import httpx as _httpx


def _fake_dns(mapping):
    def getaddrinfo(host, port, *a, **kw):
        if host not in mapping:
            raise _socket.gaierror("unknown host")
        return [(_socket.AF_INET, _socket.SOCK_STREAM, 6, "", (mapping[host], port))]

    return getaddrinfo


def _mock_client(monkeypatch, handler, seen):
    real_client = _httpx.Client

    def record(request):
        seen.append(str(request.url))
        return handler(request)

    monkeypatch.setattr(
        ingest_route.httpx,
        "Client",
        lambda **kw: real_client(transport=_httpx.MockTransport(record), **kw),
    )


@pytest.mark.parametrize("internal_ip", ["127.0.0.1", "169.254.169.254", "10.1.2.3", "100.64.0.1"])
def test_fetch_blocks_dns_names_resolving_to_internal_ips(monkeypatch, internal_ip):
    monkeypatch.setattr(ingest_route.socket, "getaddrinfo", _fake_dns({"evil.example": internal_ip}))
    seen = []
    _mock_client(monkeypatch, lambda r: _httpx.Response(200, text="secret"), seen)
    with pytest.raises(ValueError, match="non-public"):
        ingest_route._fetch_public_url("http://evil.example/")
    assert seen == []  # never connected


def test_fetch_blocks_redirect_to_internal_before_connecting(monkeypatch):
    monkeypatch.setattr(ingest_route.socket, "getaddrinfo", _fake_dns({"good.example": "93.184.216.34"}))
    seen = []
    _mock_client(
        monkeypatch,
        lambda r: _httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data/"}),
        seen,
    )
    with pytest.raises(Exception):
        ingest_route._fetch_public_url("http://good.example/start")
    assert seen == ["http://good.example/start"]


def test_fetch_follows_public_redirect_and_returns_body(monkeypatch):
    monkeypatch.setattr(ingest_route.socket, "getaddrinfo", _fake_dns({"good.example": "93.184.216.34"}))
    seen = []

    def handler(r):
        if r.url.path == "/start":
            return _httpx.Response(301, headers={"location": "/article"})
        return _httpx.Response(200, text="<title>Hi</title><p>body</p>")

    _mock_client(monkeypatch, handler, seen)
    resp = ingest_route._fetch_public_url("http://good.example/start")
    assert resp.status_code == 200 and "body" in resp.text
    assert seen == ["http://good.example/start", "http://good.example/article"]


def test_fetch_rejects_oversized_body(monkeypatch):
    monkeypatch.setattr(ingest_route.socket, "getaddrinfo", _fake_dns({"good.example": "93.184.216.34"}))
    monkeypatch.setattr(ingest_route, "MAX_URL_FETCH_BYTES", 1000)
    _mock_client(monkeypatch, lambda r: _httpx.Response(200, content=b"x" * 5000), [])
    with pytest.raises(ValueError, match="too large"):
        ingest_route._fetch_public_url("http://good.example/big")


def test_fetch_rejects_redirect_loop(monkeypatch):
    monkeypatch.setattr(ingest_route.socket, "getaddrinfo", _fake_dns({"good.example": "93.184.216.34"}))
    _mock_client(monkeypatch, lambda r: _httpx.Response(302, headers={"location": "/again"}), [])
    with pytest.raises(ValueError, match="too many redirects"):
        ingest_route._fetch_public_url("http://good.example/")


def test_validate_rejects_ipv4_mapped_ipv6_loopback(client):
    res = client.post("/ingest/url", json={"url": "http://[::ffff:127.0.0.1]/"})
    assert res.status_code == 400
