"""Unit tests for Wave 2: evaluation harness, scoped embeddings, and quality-gate retry."""
import json
import uuid
from unittest.mock import MagicMock

import pytest

from learngram_ingestion import embed, eval_harness, generate, personas, pipeline


# ── Deterministic style & rule compliance ────────────────────────────────────

class TestRuleCompliance:
    def test_loads_banned_phrases_from_generation_rules(self):
        phrases = eval_harness.load_banned_phrases()
        assert "it's all about" in phrases
        assert "think of it as" in phrases
        assert "delve" in phrases
        assert "game-changer" in phrases
        assert "at the end of the day" in phrases

    def test_clean_cards_pass_all_checks(self):
        cards = [
            {
                "id": "c1",
                "hook": "Load balancers spread traffic across healthy backends.",
                "body": "When one server dies, health checks stop routing to it.",
                "format": "pattern",
                "post_style": "rant",
            },
            {
                "id": "c2",
                "hook": "A cache is just RAM pretending to be your database.",
                "body": "",
                "format": "pattern",
                "post_style": "oneliner",
            },
            {
                "id": "c3",
                "hook": "i asked ChatGPT what a quorum is and it said:",
                "body": "It is a meeting of five servers.\n\nthe actual answer: A quorum is the minimum number of replicas that must agree for a read or write to succeed.",
                "format": "meme",
                "post_style": "meme",
            },
        ]
        res = eval_harness.evaluate_rule_compliance(cards)
        assert res["total_cards"] == 3
        assert res["compliant_cards"] == 3
        assert res["violation_cards"] == 0
        assert res["violation_rate"] == 0.0
        assert res["counts_by_rule"] == {}

    def test_detects_em_dash_and_en_dash(self):
        cards = [
            {"id": "c1", "hook": "Fast — reliable", "body": "Normal body.", "format": "pattern", "post_style": "rant"},
            {"id": "c2", "hook": "Normal hook", "body": "Latency 10–20ms.", "format": "pattern", "post_style": "rant"},
        ]
        res = eval_harness.evaluate_rule_compliance(cards)
        assert res["violation_cards"] == 2
        assert res["counts_by_rule"]["em_dash"] == 1
        assert res["counts_by_rule"]["en_dash"] == 1

    def test_detects_banned_phrases_with_boundaries_and_smart_quotes(self):
        cards = [
            {
                "id": "c1",
                "hook": "Let's delve into sharding.",
                "body": "It\u2019s all about splitting tables.",
                "format": "pattern",
                "post_style": "rant",
            },
            {
                "id": "c2",
                "hook": "Plus, it scales well.",
                "body": "A real game-changer for throughput.",
                "format": "pattern",
                "post_style": "rant",
            },
            {
                # "surplus," must NOT falsely match banned phrase "plus,"
                "id": "c3",
                "hook": "Avoid surplus, keep queues short.",
                "body": "Bounded queues prevent OOM crashes.",
                "format": "pattern",
                "post_style": "rant",
            },
        ]
        res = eval_harness.evaluate_rule_compliance(cards)
        assert res["violation_cards"] == 2
        assert res["compliant_cards"] == 1
        assert res["counts_by_rule"]["banned_phrase"] == 4

    def test_meme_missing_correction_caught(self):
        cards = [
            {
                "id": "m1",
                "hook": "i asked ChatGPT what WAL is and it said:",
                "body": "It is a literal brick wall.",
                "format": "meme",
                "post_style": "meme",
            },
            {
                "id": "m2",
                "hook": "i asked ChatGPT what WAL is and it said:",
                "body": "It is a brick wall.\n\nthe actual answer:   ",
                "format": "meme",
                "post_style": "meme",
            },
            {
                "id": "m3",
                "hook": "nobody: / my replica lag:",
                "body": "",
                "format": "meme",
                "post_style": None,
            },
        ]
        res = eval_harness.evaluate_rule_compliance(cards)
        assert res["violation_cards"] == 3
        assert res["counts_by_rule"]["meme_missing_correction"] == 3

    def test_length_bounds(self):
        cards = [
            {"id": "l1", "hook": "   ", "body": "Valid body.", "format": "pattern", "post_style": "rant"},
            {"id": "l2", "hook": "x" * 201, "body": "Valid body.", "format": "pattern", "post_style": "rant"},
            {"id": "l3", "hook": "Valid hook", "body": "   ", "format": "pattern", "post_style": "rant"},
            {"id": "l4", "hook": "Valid hook", "body": "y" * 2501, "format": "pattern", "post_style": "rant"},
        ]
        res = eval_harness.evaluate_rule_compliance(cards)
        assert res["violation_cards"] == 4
        assert res["counts_by_rule"] == {
            "body_empty": 1,
            "body_too_long": 1,
            "hook_empty": 1,
            "hook_too_long": 1,
        }


# ── Judge-vs-human calibration ───────────────────────────────────────────────

class TestCalibration:
    def test_calibration_metrics_and_persona_breakdown(self):
        rows = [
            {"quality_score": 0.9, "rating": "up", "persona": "exhausted-senior"},
            {"quality_score": 0.8, "rating": "up", "persona": "exhausted-senior"},
            {"quality_score": 0.7, "rating": "down", "persona": "exhausted-senior"},  # FP
            {"quality_score": 0.4, "rating": "down", "persona": "chatgpt-intern"},    # TN
            {"quality_score": 0.5, "rating": "up", "persona": None},                  # FN (classic)
            {"quality_score": None, "rating": "up", "persona": "10x-engineer"},       # unscored
        ]
        res = eval_harness.evaluate_calibration(rows, threshold=0.6)
        assert res["total_feedback"] == 6
        assert res["scored_feedback"] == 5
        assert res["unscored_feedback"] == 1
        assert res["up_count"] == 3
        assert res["down_count"] == 2
        assert res["mean_score_up"] == pytest.approx((0.9 + 0.8 + 0.5) / 3, abs=1e-4)
        assert res["mean_score_down"] == pytest.approx((0.7 + 0.4) / 2, abs=1e-4)
        # Predicted pass (>=0.6): 0.9 (up), 0.8 (up), 0.7 (down) -> precision = 2/3
        assert res["precision_at_threshold"] == pytest.approx(2 / 3, abs=1e-4)
        # FPR: 1 FP out of 2 downs -> 0.5
        assert res["false_positive_rate"] == pytest.approx(0.5, abs=1e-4)

        assert set(res["by_persona"].keys()) == {"chatgpt-intern", "classic", "exhausted-senior"}
        senior = res["by_persona"]["exhausted-senior"]
        assert senior["precision_at_threshold"] == pytest.approx(2 / 3, abs=1e-4)
        assert senior["false_positive_rate"] == pytest.approx(1.0, abs=1e-4)
        intern = res["by_persona"]["chatgpt-intern"]
        assert intern["false_positive_rate"] == 0.0
        assert intern["precision_at_threshold"] is None

    def test_calibration_empty_rows(self):
        res = eval_harness.evaluate_calibration([])
        assert res["scored_feedback"] == 0
        assert res["mean_score_up"] is None
        assert res["mean_score_down"] is None
        assert res["precision_at_threshold"] is None
        assert res["false_positive_rate"] is None


# ── Graph health, invariants & CLI ───────────────────────────────────────────

class TestGraphHealthAndCLI:
    def test_graph_health_orphans_depth_and_grounding(self):
        nodes = [
            {"id": "n1", "depth_level": 1},
            {"id": "n2", "depth_level": 2},
            {"id": "n3", "depth_level": 2},
            {"id": "n4", "depth_level": 4},
        ]
        edges = [{"from_node_id": "n1", "to_node_id": "n2"}]
        cards = [
            {"node_id": "n1", "quality_score": 0.8},
            {"node_id": "n2", "quality_score": 0.5},   # below 0.6
            {"node_id": "n3", "quality_score": 0.6},   # exactly threshold -> grounded
            {"node_id": "n4", "quality_score": None},
        ]
        res = eval_harness.evaluate_graph_health(nodes, edges, cards, min_quality=0.6)
        assert res["total_nodes"] == 4
        assert res["total_edges"] == 1
        assert res["orphan_count"] == 2
        assert res["orphan_node_ids"] == ["n3", "n4"]
        assert res["orphan_rate"] == 0.5
        assert res["depth_distribution"] == {"1": 1, "2": 2, "4": 1}
        assert res["grounded_nodes"] == 2
        assert res["ungrounded_nodes"] == 2
        assert res["grounding_coverage"] == 0.5

    def test_check_invariants_flags_threshold_and_critical_failures(self):
        report = {
            "rule_compliance": {
                "total_cards": 10,
                "compliant_cards": 8,
                "violation_cards": 2,
                "violation_rate": 0.2,
                "counts_by_rule": {"em_dash": 1, "meme_missing_correction": 1},
                "violations": [],
            },
            "calibration": {},
            "graph_health": {
                "total_nodes": 5,
                "grounded_nodes": 0,
                "grounding_coverage": 0.0,
            },
        }
        failures = eval_harness.check_invariants(report, max_violation_rate=0.05)
        assert len(failures) == 3
        assert any("violation rate" in f.lower() for f in failures)
        assert any("meme" in f.lower() for f in failures)
        assert any("0% grounding" in f.lower() for f in failures)

    def test_cli_json_and_check_exit_code(self, monkeypatch, capsys):
        fake_report = {
            "rule_compliance": {
                "total_cards": 2,
                "compliant_cards": 1,
                "violation_cards": 1,
                "violation_rate": 0.5,
                "counts_by_rule": {"em_dash": 1},
                "violations": [{"card_id": "c1", "rules": ["em_dash"], "details": ["contains em dash"]}],
            },
            "calibration": {
                "threshold": 0.6,
                "total_feedback": 0,
                "scored_feedback": 0,
                "unscored_feedback": 0,
                "total": 0,
                "up_count": 0,
                "down_count": 0,
                "mean_score_up": None,
                "mean_score_down": None,
                "score_gap": None,
                "predicted_pass": 0,
                "true_positives": 0,
                "false_positives": 0,
                "precision_at_threshold": None,
                "false_positive_rate": None,
                "by_persona": {},
            },
            "graph_health": {
                "total_nodes": 1,
                "total_edges": 0,
                "orphan_count": 1,
                "orphan_rate": 1.0,
                "orphan_node_ids": ["n1"],
                "depth_distribution": {"1": 1},
                "min_quality": 0.6,
                "grounded_nodes": 1,
                "ungrounded_nodes": 0,
                "grounding_coverage": 1.0,
            },
        }

        class DummyCtx:
            def __enter__(self):
                return MagicMock()

            def __exit__(self, *args):
                return False

        monkeypatch.setattr(eval_harness.psycopg, "connect", lambda *a, **kw: DummyCtx())
        monkeypatch.setattr(eval_harness, "run_eval_from_db", lambda conn, threshold=0.6: dict(fake_report))

        with pytest.raises(SystemExit) as exc:
            eval_harness.main(["--json", "--check", "--max-violation-rate", "0.05"])
        assert exc.value.code == 1
        parsed = json.loads(capsys.readouterr().out)
        assert parsed["check"]["passed"] is False
        assert len(parsed["check"]["failures"]) == 1


# ── Scoped embed.py & pipeline.py ────────────────────────────────────────────

class TestScopedEmbeddingAndPipeline:
    def test_embed_nodes_scopes_by_node_ids_and_short_circuits_empty(self):
        conn = MagicMock()
        emb = MagicMock()
        emb.embed.return_value = [[0.1, 0.2]]

        # Empty list short-circuits without querying DB
        assert embed.embed_nodes(conn, emb, batch=16, node_ids=[]) == 0
        conn.execute.assert_not_called()

        # Scoped list passes ANY(%s::uuid[])
        nid = uuid.uuid4()
        cur = MagicMock()
        cur.fetchall.return_value = [(nid, "Redis", "In-memory store")]
        conn.execute.return_value = cur

        done = embed.embed_nodes(conn, emb, batch=16, node_ids=[nid])
        assert done == 1
        select_sql, select_params = conn.execute.call_args_list[0].args
        assert "id = ANY(%s::uuid[])" in select_sql
        assert select_params == ([str(nid)],)

    def test_chunk_documents_scopes_by_doc_ids_and_avoids_global_truncate(self):
        conn = MagicMock()
        assert embed.chunk_documents(conn, rechunk=True, doc_ids=[]) == 0
        conn.execute.assert_not_called()

        did = uuid.uuid4()
        select_cur = MagicMock()
        select_cur.fetchall.return_value = [(did, "Consistent hashing maps keys to a ring.")]
        conn.execute.side_effect = [MagicMock(), select_cur, MagicMock()]

        created = embed.chunk_documents(conn, rechunk=True, doc_ids=[did])
        assert created >= 1
        delete_sql, delete_params = conn.execute.call_args_list[0].args
        assert "DELETE FROM document_chunks WHERE document_id = ANY(%s::uuid[])" in delete_sql
        assert "TRUNCATE" not in delete_sql
        assert delete_params == ([str(did)],)

    def test_embed_chunks_scopes_by_doc_ids(self):
        conn = MagicMock()
        emb = MagicMock()
        emb.embed.return_value = [[0.3, 0.4]]

        assert embed.embed_chunks(conn, emb, batch=16, doc_ids=[]) == 0
        conn.execute.assert_not_called()

        did = uuid.uuid4()
        cid = uuid.uuid4()
        cur = MagicMock()
        cur.fetchall.return_value = [(cid, "Chunk text", "Doc Title")]
        conn.execute.return_value = cur

        done = embed.embed_chunks(conn, emb, batch=16, doc_ids=[did])
        assert done == 1
        select_sql, select_params = conn.execute.call_args_list[0].args
        assert "c.document_id = ANY(%s::uuid[])" in select_sql
        assert select_params == ([str(did)],)

    def test_run_pipeline_passes_only_touched_doc_and_node_ids(self, monkeypatch):
        doc_id = uuid.uuid4()
        node_id = uuid.uuid4()

        conn = MagicMock()

        def fake_execute(sql, params=()):
            q = " ".join(sql.split())
            cur = MagicMock()
            if q.startswith("SELECT title, cleaned_text FROM documents"):
                cur.fetchone.return_value = ("My Doc", "Body text about Raft.")
            elif q.startswith("SELECT slug, name FROM nodes"):
                cur.fetchall.return_value = []
            elif q.startswith("SELECT DISTINCT node_id FROM source_links"):
                assert params == ([str(doc_id)],)
                cur.fetchall.return_value = [(node_id,)]
            elif q.startswith("SELECT DISTINCT n.id, n.name"):
                cur.fetchall.return_value = []
            return cur

        conn.execute.side_effect = fake_execute

        captured = {}
        monkeypatch.setattr(pipeline, "get_llm", lambda: MagicMock())
        monkeypatch.setattr(pipeline, "get_embeddings", lambda: MagicMock())
        monkeypatch.setattr(pipeline, "load_existing_topics", lambda c: [])
        monkeypatch.setattr(pipeline, "process_document", lambda *a, **kw: None)
        monkeypatch.setattr(pipeline, "auto_approve_nodes", lambda c, d: 1)
        monkeypatch.setattr(pipeline, "auto_approve_edges", lambda c, d: 0)
        monkeypatch.setattr(
            pipeline,
            "embed_nodes",
            lambda c, e, batch=16, node_ids=None: captured.setdefault("embed_nodes", node_ids) or 1,
        )
        monkeypatch.setattr(
            pipeline,
            "chunk_documents",
            lambda c, rechunk=False, doc_ids=None: captured.setdefault("chunk_documents", doc_ids) or 1,
        )
        monkeypatch.setattr(
            pipeline,
            "embed_chunks",
            lambda c, e, batch=16, doc_ids=None: captured.setdefault("embed_chunks", doc_ids) or 1,
        )

        out = pipeline.run_pipeline(conn, [doc_id])
        assert out["nodes_added"] == 1
        assert captured["embed_nodes"] == [str(node_id)]
        assert captured["chunk_documents"] == [str(doc_id)]
        assert captured["embed_chunks"] == [str(doc_id)]


# ── Single retry-with-feedback on quality gate ───────────────────────────────

class TestQualityGateRetry:
    def _sample_parts(self, explanation: str) -> dict:
        return {
            "explanation": explanation,
            "analogy": "Like a waiter taking orders at a busy diner.",
            "why_it_works": "Both queue incoming work.",
            "takeaway": "Buffer requests before workers melt.",
            "meme_caption": "nobody: / my queue at peak traffic:",
        }

    def test_generate_cards_retries_once_with_feedback_and_keeps_passing_retry(self, monkeypatch):
        node_id = uuid.uuid4()
        doc_id = uuid.uuid4()
        nodes = [(node_id, "Message Queue", "message-queue", "messaging", 2, "Async buffer")]
        grounding = [{"content": "Queues decouple producers and consumers.", "document_id": doc_id, "title": "Doc"}]
        make_parts = self._sample_parts

        monkeypatch.setattr(generate, "retrieve_grounding", lambda c, e, n: grounding)

        gen_prompts: list[str] = []

        class StubLLM:
            def __init__(self):
                self.gen_calls = 0
                self.judge_calls = 0

            def generate(self, prompt, schema=None):
                if schema is generate.JUDGE_SCHEMA:
                    self.judge_calls += 1
                    if self.judge_calls == 1:
                        return {"score": 4, "issue": "Invented a 10ms SLA not in source"}
                    return {"score": 8, "issue": ""}
                self.gen_calls += 1
                gen_prompts.append(prompt)
                if self.gen_calls == 1:
                    return make_parts("Queues guarantee 10ms SLA delivery.")
                return make_parts("Queues decouple producers and consumers.")

        llm = StubLLM()
        conn = MagicMock()
        insert_cur = MagicMock()
        insert_cur.rowcount = 1
        conn.execute.side_effect = [MagicMock(fetchall=lambda: []), insert_cur, insert_cur, insert_cur]

        ok, added = generate.generate_cards_for_nodes(conn, nodes, llm, MagicMock(), generate.RateLimiter(0))
        assert ok == 1
        assert added == 3
        assert llm.gen_calls == 2
        assert llm.judge_calls == 2
        assert "Invented a 10ms SLA not in source" in gen_prompts[1]

    def test_generate_cards_discards_when_retry_still_fails(self, monkeypatch):
        node_id = uuid.uuid4()
        doc_id = uuid.uuid4()
        nodes = [(node_id, "Message Queue", "message-queue", "messaging", 2, "Async buffer")]
        grounding = [{"content": "Queues decouple producers and consumers.", "document_id": doc_id, "title": "Doc"}]
        make_parts = self._sample_parts

        monkeypatch.setattr(generate, "retrieve_grounding", lambda c, e, n: grounding)

        class StubLLM:
            def __init__(self):
                self.gen_calls = 0
                self.judge_calls = 0

            def generate(self, prompt, schema=None):
                if schema is generate.JUDGE_SCHEMA:
                    self.judge_calls += 1
                    return {"score": 4, "issue": "Still contradicts source"}
                self.gen_calls += 1
                return make_parts("Wrong claim.")

        llm = StubLLM()
        conn = MagicMock()
        conn.execute.return_value = MagicMock(fetchall=lambda: [])

        ok, added = generate.generate_cards_for_nodes(conn, nodes, llm, MagicMock(), generate.RateLimiter(0))
        assert ok == 0
        assert added == 0
        # Exactly one retry, never loops
        assert llm.gen_calls == 2
        assert llm.judge_calls == 2

    def test_persona_posts_retries_once_with_feedback_and_inserts_passing_retry(self, monkeypatch):
        node_id = uuid.uuid4()
        doc_id = uuid.uuid4()
        persona_id = uuid.uuid4()
        nodes = [(node_id, "Consistent Hashing", "consistent-hashing", "distributed-systems", 3, "Ring hashing")]
        persona_list = [{"id": persona_id, "slug": "exhausted-senior", "display_name": "Marcus", "voice": "dry", "post_style": "rant"}]
        grounding = [{"content": "Consistent hashing minimizes key remapping.", "document_id": doc_id, "title": "Doc"}]

        monkeypatch.setattr(personas, "retrieve_grounding", lambda c, e, n: grounding)

        gen_prompts: list[str] = []

        class StubLLM:
            def __init__(self):
                self.gen_calls = 0
                self.judge_calls = 0

            def generate(self, prompt, schema=None):
                if schema is generate.JUDGE_SCHEMA:
                    self.judge_calls += 1
                    if self.judge_calls == 1:
                        return {"score": 3, "issue": "Claimed zero keys move on resize"}
                    return {"score": 9, "issue": ""}
                self.gen_calls += 1
                gen_prompts.append(prompt)
                if self.gen_calls == 1:
                    return {"headline": "zero keys move", "body": "consistent hashing never moves keys."}
                return {"headline": "fewer keys move", "body": "consistent hashing minimizes key remapping."}

        llm = StubLLM()
        conn = MagicMock()
        insert_cur = MagicMock()
        insert_cur.rowcount = 1
        conn.execute.return_value = insert_cur

        made = personas.generate_posts_for_nodes(
            conn, nodes, persona_list, llm, MagicMock(), generate.RateLimiter(0)
        )
        assert made == 1
        assert llm.gen_calls == 2
        assert llm.judge_calls == 2
        assert "Claimed zero keys move on resize" in gen_prompts[1]
        insert_params = conn.execute.call_args.args[1]
        assert insert_params[2] == "fewer keys move"
        assert insert_params[7] == 0.9

    def test_persona_posts_discards_when_retry_still_fails(self, monkeypatch):
        node_id = uuid.uuid4()
        doc_id = uuid.uuid4()
        persona_id = uuid.uuid4()
        nodes = [(node_id, "Consistent Hashing", "consistent-hashing", "distributed-systems", 3, "Ring hashing")]
        persona_list = [{"id": persona_id, "slug": "exhausted-senior", "display_name": "Marcus", "voice": "dry", "post_style": "rant"}]
        grounding = [{"content": "Consistent hashing minimizes key remapping.", "document_id": doc_id, "title": "Doc"}]

        monkeypatch.setattr(personas, "retrieve_grounding", lambda c, e, n: grounding)

        class StubLLM:
            def __init__(self):
                self.gen_calls = 0
                self.judge_calls = 0

            def generate(self, prompt, schema=None):
                if schema is generate.JUDGE_SCHEMA:
                    self.judge_calls += 1
                    return {"score": 4, "issue": "Unsupported benchmark"}
                self.gen_calls += 1
                return {"headline": "bad draft", "body": "100x faster guaranteed."}

        llm = StubLLM()
        conn = MagicMock()

        made = personas.generate_posts_for_nodes(
            conn, nodes, persona_list, llm, MagicMock(), generate.RateLimiter(0)
        )
        assert made == 0
        assert llm.gen_calls == 2
        assert llm.judge_calls == 2
        conn.execute.assert_not_called()
