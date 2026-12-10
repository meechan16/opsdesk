"""Provider-independent LLM abstraction (OpenAI-compatible chat completions).

- Structured JSON output with schema-key validation
- Configurable model / base URL via environment
- Timeout + retry with exponential backoff
- Raises LLMUnavailable when no provider is configured so callers use rule-based fallbacks
"""
import json
import logging
import time
from dataclasses import dataclass

import requests
from django.conf import settings

logger = logging.getLogger("opsdesk.llm")


class LLMUnavailable(Exception):
    pass


class LLMError(Exception):
    pass


@dataclass
class LLMResult:
    data: dict
    provider: str
    model: str
    duration_ms: int


class LLMClient:
    def __init__(self, api_key=None, base_url=None, model=None, timeout=None, max_retries=None):
        self.api_key = api_key if api_key is not None else settings.LLM_API_KEY
        self.base_url = (base_url or settings.LLM_BASE_URL).rstrip("/")
        self.model = model or settings.LLM_MODEL
        self.timeout = timeout or settings.LLM_TIMEOUT_SECONDS
        self.max_retries = settings.LLM_MAX_RETRIES if max_retries is None else max_retries

    @property
    def available(self) -> bool:
        return bool(self.api_key)

    @property
    def provider(self) -> str:
        return "openai-compatible" if self.available else "local-rules"

    def complete_json(self, *, system: str, user: str, required_keys: list[str], temperature: float = 0.1) -> LLMResult:
        if not self.available:
            raise LLMUnavailable("No LLM_API_KEY configured")
        payload = {
            "model": self.model,
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system + "\nRespond with a single JSON object only."},
                {"role": "user", "content": user},
            ],
        }
        last_err: Exception | None = None
        start = time.monotonic()
        for attempt in range(self.max_retries + 1):
            try:
                resp = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
                    json=payload,
                    timeout=self.timeout,
                )
                if resp.status_code in (429, 500, 502, 503, 504):
                    raise LLMError(f"Provider returned {resp.status_code}")
                resp.raise_for_status()
                content = resp.json()["choices"][0]["message"]["content"]
                data = json.loads(content)
                missing = [k for k in required_keys if k not in data]
                if missing:
                    raise LLMError(f"Missing keys in LLM output: {missing}")
                return LLMResult(data, self.provider, self.model, int((time.monotonic() - start) * 1000))
            except (requests.RequestException, ValueError, KeyError, LLMError) as e:
                last_err = e
                logger.warning("LLM attempt %s failed: %s", attempt + 1, e)
                if attempt < self.max_retries:
                    time.sleep(min(2**attempt * 0.5, 4))
        raise LLMError(str(last_err))


def get_client() -> LLMClient:
    return LLMClient()
