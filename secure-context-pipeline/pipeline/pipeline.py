"""Secure context pipeline — obfuscated round-trip (P2-T2).

Order is load-bearing (ARCH §5): detect+obfuscate the **context and the query**
against the *same* session vault, run the pre-send 0-PII guard, and only then
call the LLM. Obfuscating context first means a value repeated in the query
(e.g. a name) reuses the document's token (PRD §7.5).

De-obfuscation of the response is P2-T3; persistent store, sessions, and audit
wiring are Phase 3 (P3-T5). This module is the core flow those build on.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

from audit import events
from core.models import TOKEN_RE, Session, Strategy
from core.protocols import (
    AuditSinkProtocol,
    DetectorProtocol,
    DocumentStoreProtocol,
    LLMClientProtocol,
    VaultProtocol,
)
from deobfuscation.deobfuscator import Deobfuscator
from obfuscation.engine.engine import ObfuscationEngine, Transformation
from observability.run_manifest import (
    FlowStep,
    RoundTrip,
    SourceDoc,
    build_manifest,
    write_manifest,
)
from pipeline.presend_check import assert_detected_values_obfuscated, assert_no_raw_values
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
    timings_ms: dict[str, float] = field(default_factory=dict)  # per-stage wall-clock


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
        self._detector = detector
        self._engine = ObfuscationEngine(detector, vault, default_threshold=default_threshold)
        self._llm = llm
        self._system_prompt = system_prompt

    async def answer(self, context: str, query: str) -> PipelineResult:
        t0 = time.perf_counter()
        obf_context = await self._engine.obfuscate(context)
        obf_query = await self._engine.obfuscate(query)  # same vault -> shared tokens
        t_obf = time.perf_counter()
        user_prompt = f"Context:\n{obf_context.text}\n\nQuestion: {obf_query.text}"

        # Fail-closed: nothing leaves the boundary until both guards pass.
        # (1) vault-backed: no obfuscated raw value survives in the payload.
        await assert_no_raw_values(f"{self._system_prompt}\n{user_prompt}", self._vault)
        # (2) independent backstop, run PER SEGMENT to match how the engine
        # detects (context and query separately). Detecting the concatenation
        # would let spaCy's context-sensitivity flag a benign query word (e.g.
        # "Summarize" leading a question) that the engine never saw — a
        # false-positive block. Visible types (de-identified clinical facts) are
        # allowed through by policy.
        await assert_detected_values_obfuscated(
            context, obf_context.text, self._detector, self._engine.visible_types
        )
        await assert_detected_values_obfuscated(
            query, obf_query.text, self._detector, self._engine.visible_types
        )
        t_guard = time.perf_counter()

        answer = await self._llm.complete(self._system_prompt, user_prompt)
        t_llm = time.perf_counter()
        return PipelineResult(
            obfuscated_context=obf_context.text,
            obfuscated_query=obf_query.text,
            outbound_prompt=user_prompt,
            obfuscated_answer=answer,
            transformations=obf_context.transformations + obf_query.transformations,
            timings_ms={
                "detect + obfuscate": (t_obf - t0) * 1000,
                "pre-send guard": (t_guard - t_obf) * 1000,
                "LLM call": (t_llm - t_guard) * 1000,
            },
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
        manifest_path: str | Path | None = None,
    ) -> None:
        self._store = store
        self._sessions = sessions
        self._detector = detector
        self._llm = llm
        self._audit = audit
        self._deobfuscator = deobfuscator or Deobfuscator()
        self._system_prompt = system_prompt
        self._manifest_path = manifest_path  # write a 0-PII run manifest when set

    async def upload(self, user_id: str, filename: str, data: bytes) -> str:
        return await self._store.put(user_id, filename, data)

    async def login(self, user_id: str) -> Session:
        return await self._sessions.login(user_id)

    async def ask(
        self, session: Session, doc_id: str, query: str, *, source_filename: str = "document"
    ) -> AnswerResult:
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
            match = TOKEN_RE.search(transform.surrogate)  # GENERALIZE embeds a token
            token = match.group(0) if match else None
            await self._audit.log(events.entity_detected(sid, transform.entity_type))
            await self._audit.log(events.entity_obfuscated(sid, transform.entity_type, token))
            if token is not None:
                await self._audit.log(events.token_injected_to_llm(sid, token))

        t_deobf = time.perf_counter()
        restored = await self._deobfuscator.restore(result.obfuscated_answer, vault)
        deobf_ms = (time.perf_counter() - t_deobf) * 1000
        tokens = {
            m.group(0)
            for t in result.transformations
            if (m := TOKEN_RE.search(t.surrogate))
        }
        for token in tokens:
            if token in result.obfuscated_answer:
                await self._audit.log(events.token_restored(sid, token))

        if self._manifest_path is not None:
            await self._write_manifest(session, context, result, source_filename, vault, deobf_ms)

        return AnswerResult(
            obfuscated_prompt=result.outbound_prompt,
            obfuscated_answer=result.obfuscated_answer,
            restored_answer=restored,
        )

    async def _write_manifest(
        self,
        session: Session,
        context: str,
        result: PipelineResult,
        source_filename: str,
        vault: VaultProtocol,
        deobf_ms: float | None = None,
    ) -> None:
        """Build + write the 0-PII run manifest, in-boundary (P6-T3 / P8-T3)."""
        # Round-trip verdict = reversibility: every non-redacted entity must restore
        # to its value via its surrogate (or, for a GENERALIZE span, the token
        # embedded in "descriptor token"). Generalized spans are reversible; REDACT
        # spans are intentionally not. Only the verdict + counts are persisted —
        # never the raw text (that side-by-side stays in the in-process View B).
        reversible = restored_ok = generalized = 0
        for transform in result.transformations:
            if transform.strategy is Strategy.REDACT:
                continue
            if transform.strategy is Strategy.GENERALIZE:
                generalized += 1
            match = TOKEN_RE.search(transform.surrogate)
            key = match.group(0) if match else transform.surrogate
            reversible += 1
            if await vault.restore(key) is not None:
                restored_ok += 1
        matches = restored_ok == reversible

        # Forbidden values = everything the vault can decrypt (in-boundary), so the
        # manifest builder's fail-closed guard is meaningful, not a no-op.
        forbidden = [
            value
            for surrogate in await vault.known_surrogates()
            if (value := await vault.restore(surrogate)) is not None
        ]
        surrogates = [
            (t.entity_type, t.category.value, t.surrogate) for t in result.transformations
        ]
        t = result.timings_ms
        flow = [
            FlowStep(
                "detect + obfuscate",
                f"{len(result.transformations)} entities tagged",
                True,
                t.get("detect + obfuscate"),
            ),
            FlowStep("pre-send guard", "0 PII in payload", True, t.get("pre-send guard")),
            FlowStep("LLM call", "obfuscated context + query sent", True, t.get("LLM call")),
            FlowStep("de-obfuscate", "tokens restored in response", True, deobf_ms),
            FlowStep(
                "round-trip",
                f"{restored_ok}/{reversible} reversible entities restore"
                + (f" ({generalized} generalized)" if generalized else ""),
                matches,
            ),
        ]
        manifest = build_manifest(
            session_id=session.session_id,
            source=SourceDoc(
                filename=source_filename,
                kind=Path(source_filename).suffix or ".txt",
                chars=len(context),
                words=len(context.split()),
            ),
            redacted_document=result.obfuscated_context,
            outbound_payload=result.outbound_prompt,
            surrogates=surrogates,
            round_trip=RoundTrip(
                matches=matches,
                entity_count=reversible,
                mismatch_count=reversible - restored_ok,
                generalized_count=generalized,
            ),
            flow=flow,
            forbidden_raw_values=forbidden,
        )
        write_manifest(manifest, self._manifest_path)

    async def logout(self, session: Session) -> None:
        await self._audit.log(events.vault_destroyed(session.session_id))
        await self._sessions.logout(session.session_id)
