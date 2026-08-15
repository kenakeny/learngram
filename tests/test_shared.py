"""Unit tests for learngram_shared utilities, config, and provider adapters."""
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from learngram_shared.config import Settings
from learngram_shared.db.migrate import _find_migrations_dir
from learngram_shared.db.seed import _find_seed_dir
from learngram_shared.embeddings.gemini import GeminiEmbeddings
from learngram_shared.embeddings.ollama import OllamaEmbeddings
from learngram_shared.llm.gemini import GeminiLLM
from learngram_shared.llm.ollama import OllamaLLM
from learngram_shared.vectors import to_pgvector


def test_to_pgvector_formats_floats():
    assert to_pgvector([0.1, -0.25, 1.0]) == "[0.1000000,-0.2500000,1.0000000]"
    assert to_pgvector([]) == "[]"


def test_settings_defaults():
    s = Settings(_env_file=None)
    assert s.cors_origins == "http://localhost:3000"
    assert s.rag_max_distance is None
    assert s.embedding_dim == 768


class TestOllamaParseJson:
    def test_plain_object(self):
        assert OllamaLLM._parse_json('{"a": 1, "b": "x"}') == {"a": 1, "b": "x"}

    def test_plain_array(self):
        assert OllamaLLM._parse_json('["lesson 1", "lesson 2"]') == ["lesson 1", "lesson 2"]

    def test_fenced_object(self):
        raw = "```json\n{\"ok\": true}\n```"
        assert OllamaLLM._parse_json(raw) == {"ok": True}

    def test_fenced_array(self):
        raw = "```json\n[\"one\", \"two\"]\n```"
        assert OllamaLLM._parse_json(raw) == ["one", "two"]

    def test_stray_text_around_object(self):
        raw = 'Here is the JSON:\n{"score": 9, "issue": ""}\nHope that helps!'
        assert OllamaLLM._parse_json(raw) == {"score": 9, "issue": ""}

    def test_stray_text_around_array(self):
        raw = 'Sure! ["Use concrete scenes", "Skip definitions"]\nDone.'
        assert OllamaLLM._parse_json(raw) == ["Use concrete scenes", "Skip definitions"]

    def test_array_of_objects_prefers_outer_array(self):
        raw = 'Output: [{"a": 1}, {"a": 2}] end'
        assert OllamaLLM._parse_json(raw) == [{"a": 1}, {"a": 2}]

    def test_invalid_text_raises(self):
        with pytest.raises(ValueError, match="No JSON found"):
            OllamaLLM._parse_json("no json anywhere here")


class TestGeminiLLM:
    def _make_llm(self, response_text):
        llm = object.__new__(GeminiLLM)
        llm._model = "gemini-2.5-flash"
        llm._types = SimpleNamespace(GenerateContentConfig=lambda **kw: kw)
        client = MagicMock()
        client.models.generate_content.return_value = SimpleNamespace(text=response_text)
        llm._client = client
        return llm

    def test_none_response_raises_value_error_with_schema(self):
        llm = self._make_llm(None)
        with pytest.raises(ValueError, match="empty response text"):
            llm.generate("hi", schema={"type": "object"})

    def test_none_response_raises_value_error_without_schema(self):
        llm = self._make_llm(None)
        with pytest.raises(ValueError, match="empty response text"):
            llm.generate("hi")

    def test_valid_json_response_with_schema(self):
        llm = self._make_llm('{"score": 8}')
        assert llm.generate("hi", schema={"type": "object"}) == {"score": 8}

    def test_valid_text_response_without_schema(self):
        llm = self._make_llm("hello world")
        assert llm.generate("hi") == "hello world"


class TestEmbeddingsAdapters:
    def test_gemini_embeddings_empty_list_skips_api(self):
        emb = object.__new__(GeminiEmbeddings)
        emb._client = MagicMock()
        emb._types = SimpleNamespace(EmbedContentConfig=lambda **kw: kw)
        emb._model = "text-embedding-004"

        assert emb.embed([]) == []
        emb._client.models.embed_content.assert_not_called()

    def test_gemini_embeddings_passes_output_dimensionality(self):
        emb = object.__new__(GeminiEmbeddings)
        emb._client = MagicMock()
        emb._client.models.embed_content.return_value = SimpleNamespace(
            embeddings=[SimpleNamespace(values=[0.1, 0.2])]
        )
        captured = {}

        def fake_config(**kw):
            captured.update(kw)
            return kw

        emb._types = SimpleNamespace(EmbedContentConfig=fake_config)
        emb._model = "text-embedding-004"

        out = emb.embed(["hello"], task="query")
        assert out == [[0.1, 0.2]]
        assert captured["task_type"] == "RETRIEVAL_QUERY"
        assert captured["output_dimensionality"] == 768

    def test_ollama_embeddings_empty_list_and_nomic_prefix(self):
        emb = object.__new__(OllamaEmbeddings)
        emb._model = "nomic-embed-text"
        emb._base_url = "http://localhost:11434"
        emb._needs_prefix = True
        emb._client = MagicMock()

        assert emb.embed([]) == []
        emb._client.post.assert_not_called()

        resp = MagicMock()
        resp.json.return_value = {"embeddings": [[0.5, 0.6]]}
        emb._client.post.return_value = resp

        out = emb.embed(["cache"], task="query")
        assert out == [[0.5, 0.6]]
        _, kwargs = emb._client.post.call_args
        assert kwargs["json"]["input"] == ["search_query: cache"]


def test_migrate_and_seed_find_dirs_from_any_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    migrations_dir = _find_migrations_dir()
    seed_dir = _find_seed_dir()
    assert migrations_dir.is_dir()
    assert migrations_dir.name == "migrations"
    assert seed_dir.is_dir()
    assert seed_dir.name == "seed"
