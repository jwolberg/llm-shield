"""Secure context pipeline — obfuscated round-trip (P2-T2).

Order is load-bearing (ARCH §5): detect+obfuscate the **context and the query**
against the *same* session vault, run the pre-send 0-PII guard, and only then
call the LLM. Obfuscating context first means a value repeated in the query
(e.g. a name) reuses the document's token (PRD §7.5).

De-obfuscation of the response is P2-T3; persistent store, sessions, and audit
wiring are Phase 3 (P3-T5). This module is the core flow those build on.
"""
from __future__ import annotations

from dataclasses import dataclass

from audit import events
from core.models import TOKEN_RE, Session
from core.protocols import (
    AuditSinkProtocol,
    DetectorProtocol,
    DocumentStoreProtocol,
    LLMClientProtocol,
    VaultProtocol,
)
from deobfuscation.deobfuscator import Deobfuscator
from obfuscation.engine.engine import ObfuscationEngine, Transformation
from pipeline.presend_check import assert_no_raw_values
from pipeline.session import SessionManager

#: The LLM sees only tokens; instruct it to preserve them verbatim so the
#: response can be de-obfuscated (P2-T3).
DEFAULT_SYSTEM_PROMPT = (
    "You answer questions using only the provided context. The context and "
    "question contain placeholder tokens in square brackets (e.g. "
    "[PII_NAME_a1b2]) and realistic substitute values that stand in for "
    "redacted sensitive data. Treat each bracketed token as a stable, opaque "
    "identifier: reuse the exact token verbatim in your answer wherever you "
    "refer to that entity, and never invent, alter, or unwrap a token."
)


@dataclass(frozen=True, slots=True)
class PipelineResult:
    obfuscated_context: str
    obfuscated_query: str
    outbound_prompt: str  # exactly what was sent to the LLM (0-PII, inspectable)
    obfuscated_answer: str  # raw LLM output; still tokenized until P2-T3
    transformations: tuple[Transformation, ...] = ()  # context + query obfuscations


class Pipeline:
    def __init__(
        self,
        *,
        detector: DetectorProtocol,
        vault: VaultProtocol,
        llm: LLMClientProtocol,
        default_threshold: float = 0.5,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        self._vault = vault
        self._engine = ObfuscationEngine(detector, vault, default_threshold=default_threshold)
        self._llm = llm
        self._system_prompt = system_prompt

    async def answer(self, context: str, query: str) -> PipelineResult:
        obf_context = await self._engine.obfuscate(context)
        obf_query = await self._engine.obfuscate(query)  # same vault -> shared tokens
        user_prompt = f"Context:\n{obf_context.text}\n\nQuestion: {obf_query.text}"

        # Fail-closed: nothing leaves the boundary until this passes.
        await assert_no_raw_values(f"{self._system_prompt}\n{user_prompt}", self._vault)

        answer = await self._llm.complete(self._system_prompt, user_prompt)
        return PipelineResult(
            obfuscated_context=obf_context.text,
            obfuscated_query=obf_query.text,
            outbound_prompt=user_prompt,
            obfuscated_answer=answer,
            transformations=obf_context.transformations + obf_query.transformations,
        )


@dataclass(frozen=True, slots=True)
class AnswerResult:
    obfuscated_prompt: str  # what the LLM saw (provably 0-PII)
    obfuscated_answer: str  # what the LLM returned (still tokenized)
    restored_answer: str  # what the user sees (real values, no tokens)


class SecurePipeline:
    """End-to-end orchestrator (P3-T5): store -> session -> detect/obfuscate ->
    pre-send guard -> LLM -> de-obfuscate, with an audit event at each step.

    Composes the per-request ``Pipeline`` with the document store, session
    manager, de-obfuscator, and audit sink so a caller (e.g. ``demo.py``) drives
    the whole flow as upload -> login -> ask -> logout.
    """

    def __init__(
        self,
        *,
        store: DocumentStoreProtocol,
        sessions: SessionManager,
        detector: DetectorProtocol,
        llm: LLMClientProtocol,
        audit: AuditSinkProtocol,
        deobfuscator: Deobfuscator | None = None,
        system_prompt: str = DEFAULT_SYSTEM_PROMPT,
    ) -> None:
        self._store = store
        self._sessions = sessions
        self._detector = detector
        self._llm = llm
        self._audit = audit
        self._deobfuscator = deobfuscator or Deobfuscator()
        self._system_prompt = system_prompt

    async def upload(self, user_id: str, filename: str, data: bytes) -> str:
        return await self._store.put(user_id, filename, data)

    async def login(self, user_id: str) -> Session:
        return await self._sessions.login(user_id)

    async def ask(self, session: Session, doc_id: str, query: str) -> AnswerResult:
        context = await self._store.get(session.user_id, doc_id)
        vault = await self._sessions.vault_for(session.session_id)

        pipeline = Pipeline(
            detector=self._detector,
            vault=vault,
            llm=self._llm,
            system_prompt=self._system_prompt,
        )
        result = await pipeline.answer(context, query)

        # Audit logs token ids + types only. A pseudonym surrogate is a realistic
        # fake value (not a token id), so it is recorded by type without a token;
        # injection/restoration events are token-specific.
        sid = session.session_id
        for transform in result.transformations:
            token = transform.surrogate if TOKEN_RE.fullmatch(transform.surrogate) else None
            await self._audit.log(events.entity_detected(sid, transform.entity_type))
            await self._audit.log(events.entity_obfuscated(sid, transform.entity_type, token))
            if token is not None:
                await self._audit.log(events.token_injected_to_llm(sid, token))

        restored = await self._deobfuscator.restore(result.obfuscated_answer, vault)
        tokens = {t.surrogate for t in result.transformations if TOKEN_RE.fullmatch(t.surrogate)}
        for token in tokens:
            if token in result.obfuscated_answer:
                await self._audit.log(events.token_restored(sid, token))

        return AnswerResult(
            obfuscated_prompt=result.outbound_prompt,
            obfuscated_answer=result.obfuscated_answer,
            restored_answer=restored,
        )

    async def logout(self, session: Session) -> None:
        await self._audit.log(events.vault_destroyed(session.session_id))
        await self._sessions.logout(session.session_id)
