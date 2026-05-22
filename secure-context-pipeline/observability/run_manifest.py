"""0-PII run manifest (P6-T2, from docs/spec.md).

A per-run, **0-PII** artifact written **in-boundary** by the pipeline and read by
the (shareable) Streamlit console, so the console can show the redacted document,
the request flow, tagged entities, and a round-trip verdict — without the live
pipeline state and without persisting any raw value.

What it deliberately holds: source-document *metadata* (not raw content), the
**obfuscated** document + payload (already 0-PII — destined for an external LLM),
entity tags (type + category + token-id + offsets over the *obfuscated* text),
flow step statuses, and a round-trip **verdict** (a boolean + counts — NOT the raw
original/restored text; that comparison stays in the in-process View B).

``build_manifest`` is **fail-closed**: it raises ``ManifestLeakError`` if any
forbidden raw value would land in a persisted field (PRD §7.9 / §9; ARCH §5).
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from core.models import TOKEN_RE, appears_as_token


class ManifestLeakError(RuntimeError):
    """Raised when a would-be manifest contains a raw value (blocks the write)."""

    def __init__(self, leaked: list[str]) -> None:
        self.leaked = leaked
        super().__init__(f"run manifest blocked: raw value(s) present for {leaked}")


@dataclass(frozen=True, slots=True)
class SourceDoc:
    filename: str
    kind: str  # extension, e.g. ".pdf"
    chars: int
    words: int


@dataclass(frozen=True, slots=True)
class EntityTag:
    entity_type: str
    category: str
    token: str | None  # the surrogate if it's a token id; None for a pseudonym
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class FlowStep:
    name: str
    detail: str
    ok: bool
    duration_ms: float | None = None  # wall-clock for the stage; None for non-timed steps


@dataclass(frozen=True, slots=True)
class RoundTrip:
    matches: bool  # every reversible entity restores to its value
    entity_count: int
    mismatch_count: int
    generalized_count: int = 0  # entities replaced by descriptor + reversible token


@dataclass(frozen=True, slots=True)
class RunManifest:
    generated_at: str
    session_id: str
    source: SourceDoc
    redacted_document: str  # obfuscated context (0-PII)
    outbound_payload: str  # exact text sent to the LLM (0-PII)
    tags: tuple[EntityTag, ...]
    flow: tuple[FlowStep, ...]
    round_trip: RoundTrip


def _tags_for(
    redacted_document: str, surrogates: Sequence[tuple[str, str, str]]
) -> tuple[EntityTag, ...]:
    """Locate each unique surrogate in the obfuscated text → highlight spans."""
    tags: list[EntityTag] = []
    seen: set[str] = set()
    for entity_type, category, surrogate in surrogates:
        if not surrogate or surrogate in seen:
            continue
        seen.add(surrogate)
        token = surrogate if TOKEN_RE.fullmatch(surrogate) else None
        start = redacted_document.find(surrogate)
        while start != -1:
            tags.append(EntityTag(entity_type, category, token, start, start + len(surrogate)))
            start = redacted_document.find(surrogate, start + len(surrogate))
    tags.sort(key=lambda tag: tag.start)
    return tuple(tags)


def build_manifest(
    *,
    session_id: str,
    source: SourceDoc,
    redacted_document: str,
    outbound_payload: str,
    surrogates: Sequence[tuple[str, str, str]],  # (entity_type, category, surrogate)
    round_trip: RoundTrip,
    flow: Sequence[FlowStep],
    forbidden_raw_values: Iterable[str],
    generated_at: datetime | None = None,
) -> RunManifest:
    # Fail-closed: nothing with a raw value gets persisted.
    haystack = f"{redacted_document}\n{outbound_payload}"
    # Word-boundary match (like the engine sweep / leak guards) so a short value
    # isn't false-flagged inside a longer word ("lien" within "liens").
    leaked = sorted({value for value in forbidden_raw_values if appears_as_token(value, haystack)})
    if leaked:
        raise ManifestLeakError(leaked)
    return RunManifest(
        generated_at=(generated_at or datetime.now(timezone.utc)).isoformat(),
        session_id=session_id,
        source=source,
        redacted_document=redacted_document,
        outbound_payload=outbound_payload,
        tags=_tags_for(redacted_document, surrogates),
        flow=tuple(flow),
        round_trip=round_trip,
    )


def write_manifest(manifest: RunManifest, path: str | Path) -> None:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps(asdict(manifest), indent=2), encoding="utf-8")


def read_manifest(path: str | Path) -> RunManifest | None:
    file = Path(path)
    if not file.exists():
        return None
    data = json.loads(file.read_text(encoding="utf-8"))
    return RunManifest(
        generated_at=data["generated_at"],
        session_id=data["session_id"],
        source=SourceDoc(**data["source"]),
        redacted_document=data["redacted_document"],
        outbound_payload=data["outbound_payload"],
        tags=tuple(EntityTag(**tag) for tag in data["tags"]),
        flow=tuple(FlowStep(**step) for step in data["flow"]),
        round_trip=RoundTrip(**data["round_trip"]),
    )
