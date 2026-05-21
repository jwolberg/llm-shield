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

from core.protocols import DetectorProtocol, LLMClientProtocol, VaultProtocol
from obfuscation.engine.engine import ObfuscationEngine
from pipeline.presend_check import assert_no_raw_values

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
        )
