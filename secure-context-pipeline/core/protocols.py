"""Structural interfaces (Protocols) for swappable components (ARCH §3).

I/O-bound components (vault, store, LLM, audit) are async per the project's
async-everywhere NFR (PRD §8). Detection is CPU-bound and stays synchronous; the
pipeline offloads it to an executor rather than faking async (see
docs/implementation-notes.md).
"""
from __future__ import annotations

from collections.abc import Callable
from typing import Protocol, runtime_checkable

from core.models import AuditEvent, DocumentInfo, EntitySpan


@runtime_checkable
class DetectorProtocol(Protocol):
    def detect(self, text: str) -> list[EntitySpan]: ...


@runtime_checkable
class VaultProtocol(Protocol):
    # `mint` produces a fresh surrogate; the vault owns consistency + collision
    # checking, decoupled from obfuscation strategies (see vault/vault.py).
    async def obfuscate(self, value: str, mint: Callable[[], str]) -> str: ...
    async def restore(self, surrogate: str) -> str | None: ...
    # Pre-send guard support: surrogates whose raw value appears in `text`
    # (token ids only, never raw values). Empty == nothing leaked.
    async def find_leaks(self, text: str) -> list[str]: ...
    # De-obfuscation support: the obfuscated forms this vault knows (tokens +
    # pseudonyms), so the deobfuscator can locate them in an LLM response.
    async def known_surrogates(self) -> list[str]: ...
    async def destroy(self) -> None: ...


@runtime_checkable
class DocumentStoreProtocol(Protocol):
    async def put(self, user_id: str, filename: str, data: bytes) -> str: ...
    async def get(self, user_id: str, doc_id: str) -> str: ...
    async def list_documents(self, user_id: str) -> list[DocumentInfo]: ...


@runtime_checkable
class LLMClientProtocol(Protocol):
    async def complete(self, system_prompt: str, user_prompt: str) -> str: ...


@runtime_checkable
class AuditSinkProtocol(Protocol):
    async def log(self, event: AuditEvent) -> None: ...
    async def query(self, *, session_id: str | None = None) -> list[AuditEvent]: ...
