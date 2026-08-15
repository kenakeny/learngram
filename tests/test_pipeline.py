"""Unit tests for learngram_ingestion pipeline, validators, RAG, and RLHF tuning."""
import uuid
from unittest.mock import MagicMock

import pytest

from learngram_ingestion import extract, generate, graph_ops, personas, pipeline, retrieval, text_utils, tune_analogies


# ── text_utils ────────────────────────────────────────────────────────────────

class TestTextUtils:
    def test_detect_topics_word_boundaries(self):
        # "capacity" must NOT match "cap", "database" / "based" must NOT match "base"
        assert "distributed-systems" not in text_utils.detect_topics("High capacity planning")
        assert "consistency" not in text_utils.detect_topics("A web-based database app")
        assert "databases" in text_utils.detect_topics("A web-based database app")

        # True whole-word / phrase matches
        assert "distributed-systems" in text_utils.detect_topics("The CAP theorem explains partitions")
        assert "distributed-systems" in text_utils.detect_topics("Horizontal scalability matters")
        assert "consistency" in text_utils.detect_topics("ACID vs BASE semantics")
        assert "messaging" in text_utils.detect_topics("Using pub/sub with Kafka")

    def test_detect_topics_default(self):
        assert text_utils.detect_topics("nothing technical here") == []
        assert text_utils.detect_topics("nothing technical here", default=["general"]) == ["general"]

    def test_strip_boilerplate(self):
        raw = "Load balancers spread traffic.\nSubscribe to our newsletter!\nJoin our Discord community.\nHealth checks detect dead nodes."
        cleaned = text_utils.strip_boilerplate(raw)
        assert "Load balancers spread traffic." in cleaned
        assert "Health checks detect dead nodes." in cleaned
        assert "newsletter" not in cleaned
        assert "Discord" not in cleaned

    def test_split_markdown_by_h2(self):
        prose = "This is a solid technical explanation of consistent hashing. " * 6
        md = (
            "# Preamble\nShort intro.\n\n"
            f"## Consistent Hashing\n{prose}\n\n"
            f"## Table of Contents\n{prose}\n\n"
            "## Code Only\n```python\n" + ("x = 1\n" * 80) + "```\n\n"
            "## `bad_heading`\n" + prose + "\n"
        )
        sections = text_utils.split_markdown_by_h2(md)
        assert len(sections) == 1
        assert sections[0]["heading"] == "Consistent Hashing"
        assert sections[0]["anchor"] == "consistent-hashing"

    def test_chunk_preserves_boundaries_and_overlap(self):
        paras = [f"Paragraph {i}. " + ("word " * 40) for i in range(10)]
        text = "\n\n".join(paras)
        chunks = text_utils.chunk(text, size=500, overlap=250)
        assert len(chunks) > 2
        for c in chunks:
            assert len(c) <= 600  # unit + separator tolerance
            assert c.startswith("Paragraph ")


# ── extract ───────────────────────────────────────────────────────────────────

class TestExtract:
    def test_normalize_topic(self):
        assert extract._normalize_topic("  Stream Processing! ") == "stream-processing"
        assert len(extract._normalize_topic("a" * 60)) == 40

    def test_extract_json(self):
        assert extract._extract_json('{"new_nodes_proposed": []}') == {"new_nodes_proposed": []}
        assert extract._extract_json('Sure:\n{"ok": 1}\nthanks') == {"ok": 1}

    def test_validate_node(self):
        valid = {
            "name": "Consistent Hashing",
            "slug": "consistent-hashing",
            "short_description": "Distributes keys across a ring to minimize remapping.",
            "topic": "Distributed Systems",
            "depth_level": 3,
        }
        assert extract._validate_node(dict(valid), set()) is None
        assert extract._validate_node(dict(valid), {"consistent-hashing"}) is not None

        bad_code = dict(valid, name="foo(x).shape")
        assert extract._validate_node(bad_code, set()) == "name contains code fragments"

        bad_depth = dict(valid, depth_level=9)
        assert extract._validate_node(bad_depth, set()) == "depth_level must be int 1-5"

        bad_slug = dict(valid, slug="Bad_Slug!")
        assert "invalid slug" in extract._validate_node(bad_slug, set())

    def test_validate_edge(self):
        slugs = {"a", "b"}
        assert extract._validate_edge(
            {"from_slug": "a", "to_slug": "b", "relationship_type": "used_in"}, slugs
        ) is None
        assert extract._validate_edge(
            {"from_slug": "a", "to_slug": "a", "relationship_type": "used_in"}, slugs
        ) == "self-loop"
        assert "invalid relationship_type" in extract._validate_edge(
            {"from_slug": "a", "to_slug": "b", "relationship_type": "invented"}, slugs
        )
        assert "unknown to_slug" in extract._validate_edge(
            {"from_slug": "a", "to_slug": "missing", "relationship_type": "used_in"}, slugs
        )


# ── generate & personas ───────────────────────────────────────────────────────

class TestGenerateHelpers:
    def test_rate_limit_detection_and_backoff(self):
        assert generate._is_rate_limit(RuntimeError("HTTP 429 Too Many Requests"))
        assert generate._is_rate_limit(RuntimeError("RESOURCE_EXHAUSTED quota"))
        assert not generate._is_rate_limit(ValueError("bad json"))

        assert generate._retry_after_seconds(RuntimeError("Please retry after 12.5s"), 0) == 12.5
        assert generate._retry_after_seconds(RuntimeError("429"), 2) == 4.0

    def test_generate_with_retry_retries_on_429(self, monkeypatch):
        monkeypatch.setattr(generate.time, "sleep", lambda _: None)
        calls = {"n": 0}

        class FlakyLLM:
            def generate(self, prompt, schema=None):
                calls["n"] += 1
                if calls["n"] < 3:
                    raise RuntimeError("429 rate limit")
                return {"ok": True}

        res = generate.generate_with_retry("hi", {"type": "object"}, FlakyLLM(), generate.RateLimiter(0))
        assert res == {"ok": True}
        assert calls["n"] == 3

    def test_generate_with_retry_does_not_retry_non_rate_limit(self, monkeypatch):
        monkeypatch.setattr(generate.time, "sleep", lambda _: None)
        calls = {"n": 0}

        class BrokenLLM:
            def generate(self, prompt, schema=None):
                calls["n"] += 1
                raise ValueError("syntax error")

        with pytest.raises(ValueError, match="syntax error"):
            generate.generate_with_retry("hi", None, BrokenLLM(), generate.RateLimiter(0))
        assert calls["n"] == 1

    def test_first_sentence_handles_abbreviations(self):
        text = "Think of Dr. House running a triage desk, e.g. sorting patients fast. Everyone else waits."
        assert generate._first_sentence(text) == "Think of Dr. House running a triage desk, e.g. sorting patients fast."

    def test_build_cards_fans_out_three_formats(self):
        parts = {
            "explanation": "Spreads requests across servers.",
            "analogy": "It is like Dr. Strange opening portals, e.g. five doors. Nobody waits.",
            "why_it_works": "Routing is separate from work.",
            "takeaway": "One door, many rooms.",
            "meme_caption": "nobody: / my single server at 3am:",
        }
        cards = generate.build_cards(parts)
        assert [c["format"] for c in cards] == ["pattern", "analogy", "meme"]
        assert cards[1]["hook"] == "It is like Dr. Strange opening portals, e.g. five doors."

    def test_system_prompt_includes_generation_rules(self):
        rules = generate.load_generation_rules()
        system = generate.load_system_prompt()
        assert "NEVER use em dashes" in rules
        assert rules in system

    def test_persona_generate_post_retries_on_429(self, monkeypatch):
        monkeypatch.setattr(generate.time, "sleep", lambda _: None)
        calls = {"n": 0}

        class FlakyLLM:
            def generate(self, prompt, schema=None):
                calls["n"] += 1
                if calls["n"] == 1:
                    raise RuntimeError("429 quota exceeded")
                return {"headline": "Cache invalidation hurts", "body": "Two hard problems."}

        persona = {"slug": "senior", "voice": "grumpy", "post_style": "rant"}
        node = {"name": "Cache", "short_description": "Fast memory", "topic": "caching"}
        grounding = [{"content": "Caches store hot data.", "document_id": uuid.uuid4(), "title": "Doc"}]
        post = personas.generate_post(persona, node, grounding, FlakyLLM(), generate.RateLimiter(0))
        assert post is not None
        assert post["hook"] == "Cache invalidation hurts"
        assert calls["n"] == 2


# ── retrieval ─────────────────────────────────────────────────────────────────

def test_retrieval_default_max_distance(monkeypatch):
    monkeypatch.setattr(retrieval.settings, "rag_max_distance", None)
    monkeypatch.setattr(retrieval.settings, "embedding_provider", "ollama")
    assert retrieval.default_max_distance() == 0.34

    monkeypatch.setattr(retrieval.settings, "embedding_provider", "gemini")
    assert retrieval.default_max_distance() == 0.50

    monkeypatch.setattr(retrieval.settings, "rag_max_distance", 0.42)
    assert retrieval.default_max_distance() == 0.42


# ── tune_analogies ────────────────────────────────────────────────────────────

class TestTuneAnalogies:
    def test_split_merge_and_render(self):
        doc = (
            "# Voice\nStay deadpan.\n\n"
            f"{tune_analogies.LEARNED_HEADER}\n"
            "<!-- comment -->\n"
            "- Open with a scene.\n"
            "- Keep it short.\n"
        )
        base, existing = tune_analogies._split_sections(doc)
        assert "# Voice" in base
        assert existing == ["Open with a scene.", "Keep it short."]

        merged = tune_analogies.merge_lessons(existing, ["open with a scene.", "Use real stakes."])
        assert merged == ["Open with a scene.", "Keep it short.", "Use real stakes."]

        rendered = tune_analogies.render(base, merged)
        assert tune_analogies.LEARNED_HEADER in rendered
        assert "- Use real stakes." in rendered

    def test_distill_lessons_handles_dict_without_list(self):
        class WeirdDictLLM:
            def generate(self, prompt, schema=None):
                return {"error": "no list here", "status": "empty"}

        feedback = [{"rating": "up", "comment": "", "hook": "h", "body": "b", "format": "analogy"}]
        assert tune_analogies.distill_lessons(feedback, WeirdDictLLM(), limiter=generate.RateLimiter(0)) == []

    def test_distill_lessons_unwraps_wrapped_list(self):
        class WrappedLLM:
            def generate(self, prompt, schema=None):
                return {"lessons": ["Use concrete scenes", "Skip textbook intros"]}

        feedback = [{"rating": "up", "comment": "", "hook": "h", "body": "b", "format": "analogy"}]
        out = tune_analogies.distill_lessons(feedback, WrappedLLM(), limiter=generate.RateLimiter(0))
        assert out == ["Use concrete scenes", "Skip textbook intros"]


# ── graph_ops & two-pass pipeline ─────────────────────────────────────────────

class FakeGraphConn:
    """Minimal in-memory DB stub for graph_ops and two-pass approval tests."""

    def __init__(self):
        self.nodes: dict[str, uuid.UUID] = {}  # slug -> id
        self.edges: set[tuple[uuid.UUID, uuid.UUID, str]] = set()
        self.source_links: set[tuple[uuid.UUID, uuid.UUID]] = set()
        self.proposals: list[dict] = []  # {id, document_id, kind, payload, status}

    def execute(self, sql: str, params=()):
        q = " ".join(sql.split())
        cur = MagicMock()

        if q.startswith("INSERT INTO nodes"):
            _name, slug, _desc, _topic, _depth = params
            if slug in self.nodes:
                cur.fetchone.return_value = None
            else:
                nid = uuid.uuid4()
                self.nodes[slug] = nid
                cur.fetchone.return_value = (nid,)
        elif q.startswith("SELECT id FROM nodes WHERE slug"):
            slug = params[0]
            cur.fetchone.return_value = (self.nodes[slug],) if slug in self.nodes else None
        elif q.startswith("INSERT INTO source_links"):
            self.source_links.add((params[0], params[1]))
        elif q.startswith("INSERT INTO edges"):
            self.edges.add((params[0], params[1], params[2]))
        elif q.startswith("UPDATE proposals SET status='approved'"):
            pid = params[1]
            for p in self.proposals:
                if p["id"] == pid:
                    p["status"] = "approved"
        elif "FROM proposals WHERE document_id=%s AND kind='node'" in q:
            doc_id = params[0]
            rows = [
                (p["id"], p["payload"])
                for p in self.proposals
                if p["document_id"] == doc_id and p["kind"] == "node" and p["status"] == "pending"
            ]
            cur.fetchall.return_value = rows
        elif "FROM proposals WHERE document_id=%s AND kind='edge'" in q:
            doc_id = params[0]
            rows = [
                (p["id"], p["payload"])
                for p in self.proposals
                if p["document_id"] == doc_id and p["kind"] == "edge" and p["status"] == "pending"
            ]
            cur.fetchall.return_value = rows
        else:
            raise AssertionError(f"Unexpected SQL: {q}")
        return cur

    def commit(self):
        pass


def test_approve_node_links_source_even_when_slug_exists():
    conn = FakeGraphConn()
    existing_id = uuid.uuid4()
    conn.nodes["redis"] = existing_id
    doc_id = uuid.uuid4()
    prop_id = uuid.uuid4()
    conn.proposals.append({"id": prop_id, "document_id": doc_id, "kind": "node", "payload": {}, "status": "pending"})

    payload = {
        "name": "Redis",
        "slug": "redis",
        "short_description": "In-memory store",
        "topic": "caching",
        "depth_level": 2,
    }
    res = graph_ops.approve_node(conn, prop_id, payload, doc_id)
    assert res is None  # not a brand-new node
    assert (existing_id, doc_id) in conn.source_links
    assert conn.proposals[0]["status"] == "approved"


def test_two_pass_auto_approve_resolves_cross_document_edges():
    conn = FakeGraphConn()
    doc1, doc2 = uuid.uuid4(), uuid.uuid4()

    # Doc 1 proposes node A and an edge A -> B (where B is only proposed in Doc 2)
    conn.proposals.extend([
        {
            "id": uuid.uuid4(),
            "document_id": doc1,
            "kind": "node",
            "payload": {"name": "A", "slug": "node-a", "short_description": "d", "topic": "t", "depth_level": 1},
            "status": "pending",
        },
        {
            "id": uuid.uuid4(),
            "document_id": doc1,
            "kind": "edge",
            "payload": {"from_slug": "node-a", "to_slug": "node-b", "relationship_type": "used_in", "weight": 1.0},
            "status": "pending",
        },
        {
            "id": uuid.uuid4(),
            "document_id": doc2,
            "kind": "node",
            "payload": {"name": "B", "slug": "node-b", "short_description": "d", "topic": "t", "depth_level": 2},
            "status": "pending",
        },
    ])

    nodes_added, edges_added = graph_ops.auto_approve_documents(conn, [doc1, doc2])
    assert nodes_added == 2
    assert edges_added == 1
    assert len(conn.edges) == 1
    assert all(p["status"] == "approved" for p in conn.proposals)
