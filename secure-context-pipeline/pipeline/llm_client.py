"""LLM provider adapter (P2-T1).

An async client behind ``core.protocols.LLMClientProtocol`` so the rest of the
pipeline never imports a vendor SDK directly — swapping providers is a change
here only (ARCH §2/§3).

Two implementations:
- ``OpenAILLMClient`` — async OpenAI SDK; model id + key come from settings
  (``.env``), never hard-coded (PRD §15).
- ``MockLLMClient`` — offline, deterministic stand-in. Used by tests and as the
  demo fallback when no ``OPENAI_API_KEY`` is set, so the pipeline runs
  end-to-end without a live key (build-plan LLM-key assumption).

``build_llm_client`` picks the real client when a key is configured, else the
mock. The LLM only ever receives **obfuscated** text — the pipeline guarantees
that upstream (ARCH §5 rule 2); this module makes no such assumption itself.
"""
from __future__ import annotations

from collections.abc import Callable

from core.protocols import LLMClientProtocol
from settings import AppSettings


class MockLLMClient:
    """Offline ``LLMClientProtocol`` stand-in (no network, no key)."""

    def __init__(self, responder: Callable[[str, str], str] | None = None) -> None:
        self._responder = responder

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        if self._responder is not None:
            return self._responder(system_prompt, user_prompt)
        return f"[mock-llm] {user_prompt}"


class OpenAILLMClient:
    """Async OpenAI-backed ``LLMClientProtocol`` implementation."""

    def __init__(self, *, api_key: str, model: str, base_url: str | None = None) -> None:
        # Lazy import keeps this module importable (and the mock usable) even if
        # the openai package isn't installed.
        from openai import AsyncOpenAI

        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self._model = model

    async def complete(self, system_prompt: str, user_prompt: str) -> str:
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        )
        return response.choices[0].message.content or ""


def build_llm_client(settings: AppSettings | None = None) -> LLMClientProtocol:
    """Return an OpenAI client when a key is configured, else the offline mock."""
    settings = settings or AppSettings.from_env()
    if settings.llm_provider == "openai" and settings.openai_api_key:
        return OpenAILLMClient(api_key=settings.openai_api_key, model=settings.llm_model)
    return MockLLMClient()
