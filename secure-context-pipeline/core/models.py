"""Core domain models shared across the Secure Context Pipeline.

Small, immutable, logic-free types that define the contracts components hand off
to one another (see ARCHITECTURE.md §3). No raw sensitive value is ever placed
on an audit/log type by design (PRD §7.7).
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum


class Category(str, Enum):
    """Top-level sensitive-data category (challenge §4). Stable set."""

    PII = "PII"
    PHI = "PHI"
    LEGAL = "LEGAL"
    FIN = "FIN"


class Strategy(str, Enum):
    """Obfuscation strategy for a detected entity (PRD §7.3, §8 fail-safe)."""

    TOKENIZE = "TOKENIZE"
    PSEUDONYMIZE = "PSEUDONYMIZE"
    GENERALIZE = "GENERALIZE"
    REDACT = "REDACT"


class EventType(str, Enum):
    """Audit event taxonomy (PRD §7.7)."""

    ENTITY_DETECTED = "ENTITY_DETECTED"
    ENTITY_OBFUSCATED = "ENTITY_OBFUSCATED"
    TOKEN_INJECTED_TO_LLM_CONTEXT = "TOKEN_INJECTED_TO_LLM_CONTEXT"
    TOKEN_RESTORED = "TOKEN_RESTORED"
    VAULT_DESTROYED = "VAULT_DESTROYED"


class Direction(str, Enum):
    INBOUND = "INBOUND"
    OUTBOUND = "OUTBOUND"


# Canonical token format: [CATEGORY_ENTITYTYPE_RANDOMID] (PRD §7.3).
TOKEN_RE = re.compile(r"\[(PII|PHI|LEGAL|FIN)_([A-Z][A-Z_]*)_([0-9a-f]+)\]")


def appears_as_token(value: str, text: str) -> bool:
    """True if ``value`` occurs in ``text`` at word boundaries (not as a substring
    of a longer word). Used by the leak guards so a short value (e.g. a word
    spaCy mis-tags as a NAME, like "lien") isn't falsely reported as surviving
    inside an unrelated word ("liens"). Mirrors the obfuscation engine's
    word-boundary consistency sweep, so guard and sweep agree."""
    if not value:
        return False
    return re.search(rf"(?<!\w){re.escape(value)}(?!\w)", text) is not None


def overlaps_any(start: int, end: int, spans: Iterable[EntitySpan]) -> bool:
    """True if ``[start, end)`` overlaps any of ``spans``. Used to carve visible
    regions (kept clinical facts) out of obfuscation AND the leak guards
    consistently: a non-visible span overlapping a visible one (e.g.
    "Hemoglobin 11.1" mis-tagged NAME over a LAB_RESULT) is kept visible by the
    engine, so the guards must not flag it as a leak."""
    return any(start < s.end and s.start < end for s in spans)


@dataclass(frozen=True, slots=True)
class EntitySpan:
    """A detected sensitive entity in a source text.

    ``value`` is the raw matched substring — it lives only in-process inside the
    trust boundary and must never be logged or sent outbound.
    """

    entity_type: str
    category: Category
    start: int
    end: int
    value: str
    confidence: float

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError(f"invalid span bounds ({self.start}, {self.end})")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError(f"confidence out of range: {self.confidence}")


@dataclass(frozen=True, slots=True)
class Token:
    """Tokenization placeholder, e.g. ``[PHI_NAME_a3f2]``.

    Defines the *format* only. The random id carries no information about the
    original value; minting + collision-checking is the vault's job
    (PRD §7.3/§7.4).
    """

    category: Category
    entity_type: str
    rid: str

    def render(self) -> str:
        return f"[{self.category.value}_{self.entity_type}_{self.rid}]"

    def __str__(self) -> str:
        return self.render()


@dataclass(frozen=True, slots=True)
class AuditEvent:
    """A single compliance audit record. Carries NO raw values (PRD §7.7)."""

    timestamp: datetime
    session_id: str
    event: EventType
    entity_type: str | None = None
    token: str | None = None
    direction: Direction | None = None

    @classmethod
    def create(
        cls,
        session_id: str,
        event: EventType,
        *,
        entity_type: str | None = None,
        token: str | None = None,
        direction: Direction | None = None,
    ) -> AuditEvent:
        return cls(
            timestamp=datetime.now(timezone.utc),
            session_id=session_id,
            event=event,
            entity_type=entity_type,
            token=token,
            direction=direction,
        )


@dataclass(frozen=True, slots=True)
class Session:
    """An authenticated user session that scopes a vault (PRD §7.4)."""

    session_id: str
    user_id: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class DocumentInfo:
    """A stored document's listing entry — id + filename only, never content."""

    doc_id: str
    filename: str
