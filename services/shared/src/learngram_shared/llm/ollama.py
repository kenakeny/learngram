import json
import re
from ..config import settings


class OllamaLLM:
    def __init__(self, model: str | None = None) -> None:
        try:
            import httpx
        except ImportError as e:
            raise ImportError("Install httpx: uv add 'learngram-shared[ollama]'") from e
        self._model    = model or settings.ollama_gen_model
        self._base_url = settings.ollama_base_url
        self._client   = httpx.Client(base_url=self._base_url, timeout=180)

    def generate(self, prompt: str, schema: dict | None = None) -> str | dict | list:
        # Explicit num_predict: some models ship Modelfiles with small caps and
        # a mid-JSON truncation turns into an unparseable response downstream.
        payload: dict = {
            "model": self._model,
            "prompt": prompt,
            "stream": False,
            "options": {"num_predict": 2048},
        }
        if schema:
            # Ask for JSON output; full schema support varies by model
            payload["format"] = "json"

        resp = self._client.post("/api/generate", json=payload)
        resp.raise_for_status()
        text: str = resp.json()["response"]

        if schema:
            return self._parse_json(text)
        return text

    @staticmethod
    def _parse_json(text: str) -> dict | list:
        """Parse JSON object or array from model output, tolerating markdown fences and stray text."""
        text = text.strip()
        # Strip ```json ... ``` fences
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            # Try whichever top-level delimiter ({ or [) appears first, then the other.
            candidates = sorted(
                [(text.find("{"), r"\{.*\}"), (text.find("["), r"\[.*\]")],
                key=lambda item: item[0] if item[0] != -1 else len(text) + 1,
            )
            for pos, pattern in candidates:
                if pos == -1:
                    continue
                match = re.search(pattern, text, re.DOTALL)
                if match:
                    try:
                        return json.loads(match.group())
                    except json.JSONDecodeError:
                        continue
            raise ValueError(f"No JSON found in model response:\n{text[:300]}")
