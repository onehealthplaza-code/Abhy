"""Model-agnostic AI provider layer.

Every model call goes through `AIProvider.complete`, which returns text plus token usage so cost
can be attributed per agent and per product. Adding a provider (Anthropic, Azure OpenAI, a local
model) means implementing one class. If no provider is configured, calls raise AINotConfigured:
the platform never fabricates AI output.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Protocol

import httpx

from ...config import get_settings


class AINotConfigured(Exception):
    pass


class AIProviderError(Exception):
    pass


@dataclass
class AIResult:
    text: str
    data: dict | None
    tokens_in: int
    tokens_out: int
    model: str
    provider: str

    @property
    def cost_microusd(self) -> int:
        s = get_settings()
        return int(self.tokens_in * s.ai_cost_in_per_m + self.tokens_out * s.ai_cost_out_per_m)


class AIProvider(Protocol):
    name: str

    def complete(self, system: str, prompt: str, schema: dict | None = None) -> AIResult: ...


class OpenAIProvider:
    name = "openai"

    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 120):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def complete(self, system: str, prompt: str, schema: dict | None = None) -> AIResult:
        body: dict = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
        }
        if schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": schema, "strict": False},
            }
        try:
            resp = httpx.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=body,
                timeout=self.timeout,
            )
        except httpx.HTTPError as exc:
            raise AIProviderError(f"AI provider unreachable: {exc.__class__.__name__}") from exc
        if resp.status_code >= 400:
            raise AIProviderError(f"AI provider returned HTTP {resp.status_code}")
        payload = resp.json()
        text = payload["choices"][0]["message"].get("content") or ""
        usage = payload.get("usage") or {}
        data = None
        if schema:
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise AIProviderError("AI provider returned malformed structured output") from exc
        return AIResult(
            text=text,
            data=data,
            tokens_in=int(usage.get("prompt_tokens", 0)),
            tokens_out=int(usage.get("completion_tokens", 0)),
            model=payload.get("model", self.model),
            provider=self.name,
        )


_override: AIProvider | None = None


def set_provider_override(provider: AIProvider | None) -> None:
    """Tests (and future provider routing) can inject a provider."""
    global _override
    _override = provider


def get_provider() -> AIProvider:
    if _override is not None:
        return _override
    s = get_settings()
    if s.ai_provider == "openai" and s.openai_api_key:
        return OpenAIProvider(s.openai_api_key, s.openai_base_url, s.openai_model)
    raise AINotConfigured("No AI provider is configured. Set OPENAI_API_KEY (and optionally OPENAI_MODEL).")


def ai_status() -> dict:
    s = get_settings()
    configured = _override is not None or s.ai_configured
    return {
        "configured": configured,
        "provider": getattr(_override, "name", None) or (s.ai_provider if s.ai_configured else None),
        "model": s.openai_model if s.ai_configured else None,
    }
