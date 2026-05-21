"""Application settings, loaded from environment / ``.env`` (PRD §15: secrets via
env only, never hard-coded). The LLM model id is config-driven so swapping it is
a one-line change.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

try:
    from dotenv import load_dotenv
except ImportError:  # python-dotenv is optional at import time
    load_dotenv = None


@dataclass(frozen=True, slots=True)
class AppSettings:
    llm_provider: str = "openai"
    llm_model: str = "gpt-5.4-nano"
    openai_api_key: str | None = None
    detection_confidence_threshold: float = 0.5
    session_ttl_seconds: int = 3600

    @classmethod
    def from_env(cls, *, load_dotenv_file: bool = True) -> AppSettings:
        if load_dotenv_file and load_dotenv is not None:
            load_dotenv()
        return cls(
            llm_provider=os.getenv("LLM_PROVIDER", "openai"),
            llm_model=os.getenv("LLM_MODEL", "gpt-5.4-nano"),
            openai_api_key=os.getenv("OPENAI_API_KEY"),
            detection_confidence_threshold=float(
                os.getenv("DETECTION_CONFIDENCE_THRESHOLD", "0.5")
            ),
            session_ttl_seconds=int(os.getenv("SESSION_TTL_SECONDS", "3600")),
        )
