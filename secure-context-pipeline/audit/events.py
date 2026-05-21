"""Typed audit-event builders (P3-T3).

Thin constructors over ``AuditEvent.create`` for the PRD §7.7 taxonomy. Callers
pass only non-raw fields (entity type, surrogate/token, direction); ``AuditEvent``
has no raw-value field by construction, so the logging layer *cannot* emit an
original value (challenge R7) — these builders just make the intent explicit and
set the right ``EventType``/``Direction``.
"""
from __future__ import annotations

from core.models import AuditEvent, Direction, EventType


def entity_detected(session_id: str, entity_type: str) -> AuditEvent:
    return AuditEvent.create(session_id, EventType.ENTITY_DETECTED, entity_type=entity_type)


def entity_obfuscated(
    session_id: str, entity_type: str, token: str | None = None
) -> AuditEvent:
    # ``token`` is omitted for pseudonymized entities (their surrogate is a
    # realistic fake value, not a token id) — keeps the log to token ids + types.
    return AuditEvent.create(
        session_id, EventType.ENTITY_OBFUSCATED, entity_type=entity_type, token=token
    )


def token_injected_to_llm(session_id: str, token: str) -> AuditEvent:
    return AuditEvent.create(
        session_id,
        EventType.TOKEN_INJECTED_TO_LLM_CONTEXT,
        token=token,
        direction=Direction.OUTBOUND,
    )


def token_restored(session_id: str, token: str) -> AuditEvent:
    return AuditEvent.create(
        session_id, EventType.TOKEN_RESTORED, token=token, direction=Direction.INBOUND
    )


def vault_destroyed(session_id: str) -> AuditEvent:
    return AuditEvent.create(session_id, EventType.VAULT_DESTROYED)
