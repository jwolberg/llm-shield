"""Obfuscation engine (P1-T4) — orchestrates detect -> strategy -> vault -> text.

Ties together the three Phase-1 components: the detector (P1-T2) finds entities,
the strategy map (PRD §7.3) picks tokenize vs pseudonymize per entity type, and
the session vault (P1-T1) mints/stores the surrogate so the same value yields the
same surrogate within a session ("Token Consistency").

Fail-safe (PRD §8, ARCH §5 rule 5): a detection whose confidence is below the
entity's ``min_confidence`` is **redacted entirely** — replaced with an opaque,
non-reversible marker and never written to the vault, so an uncertain detection
can never leak as raw text.

``ObfuscationResult``/``Transformation`` live here for now; they may move to
core/models.py once the pipeline (P2) consumes them.
"""
from __future__ import annotations

import asyncio
import re
from collections.abc import Sequence
from dataclasses import dataclass

from core.models import Category, EntitySpan, Strategy
from core.protocols import DetectorProtocol, VaultProtocol
from detection.config import CATALOG_BY_NAME
from obfuscation.config import VISIBLE_ENTITY_TYPES, strategy_for
from obfuscation.strategies.base import ObfuscationStrategy
from obfuscation.strategies.generalization import Generalization
from obfuscation.strategies.pseudonymization import Pseudonymization
from obfuscation.strategies.tokenization import Tokenization


def redaction_marker(category: Category) -> str:
    """Typed, value-free, non-reversible marker for a low-confidence detection.

    Carries the *category* (never the raw value), so the LLM and the user keep
    some context — better than a bare blank (docs/USE-CASES.md #4). Not a vault
    token; never restored.
    """
    return f"[REDACTED_{category.value}]"


@dataclass(frozen=True, slots=True)
class Transformation:
    """One applied substitution (for audit / inspection). Carries no raw value."""

    entity_type: str
    category: Category
    strategy: Strategy
    surrogate: str


@dataclass(frozen=True, slots=True)
class ObfuscationResult:
    text: str
    transformations: tuple[Transformation, ...]


class ObfuscationEngine:
    def __init__(
        self,
        detector: DetectorProtocol,
        vault: VaultProtocol,
        *,
        strategies: dict[Strategy, ObfuscationStrategy] | None = None,
        default_threshold: float = 0.5,
        visible_types: frozenset[str] | None = None,
    ) -> None:
        self._detector = detector
        self._vault = vault
        self._strategies = strategies or {
            Strategy.TOKENIZE: Tokenization(),
            Strategy.PSEUDONYMIZE: Pseudonymization(),
            Strategy.GENERALIZE: Generalization(),
        }
        self._default_threshold = default_threshold
        # Entity types left visible (not obfuscated) — "hide identity, keep facts".
        self._visible_types = VISIBLE_ENTITY_TYPES if visible_types is None else visible_types

    @property
    def visible_types(self) -> frozenset[str]:
        """Entity types left in place (not obfuscated). Exposed so the pre-send
        backstop can allow them rather than flag them as surviving leaks."""
        return self._visible_types

    def _threshold_for(self, entity_type: str) -> float:
        definition = CATALOG_BY_NAME.get(entity_type)
        return definition.min_confidence if definition else self._default_threshold

    @staticmethod
    def _select_non_overlapping(spans: Sequence[EntitySpan]) -> list[EntitySpan]:
        # Presidio can emit overlapping detections from multiple recognizers.
        # Resolve by trusting the most confident span (then the longer one), and
        # drop any span that overlaps an already-chosen one. Preferring higher
        # confidence preserves surrounding non-sensitive context in the output.
        chosen: list[EntitySpan] = []
        ordered = sorted(spans, key=lambda s: (-s.confidence, -(s.end - s.start), s.start))
        for span in ordered:
            if any(span.start < c.end and c.start < span.end for c in chosen):
                continue
            chosen.append(span)
        chosen.sort(key=lambda s: s.start)
        return chosen

    async def obfuscate(self, text: str) -> ObfuscationResult:
        # Detection is CPU-bound (spaCy/Presidio); offload to a worker thread so
        # it does not block the event loop (PRD §8 async-everywhere NFR).
        detected = await asyncio.to_thread(self._detector.detect, text)
        # A visible region (a kept clinical fact) wins overlap: drop any
        # non-visible span overlapping it, so a fact mis-read as another type
        # (e.g. spaCy tagging "Hemoglobin 11.1" as a NAME) is NOT pseudonymized
        # away. Visible types are then left in place (not substituted or audited).
        visible = [s for s in detected if s.entity_type in self._visible_types]
        candidates = [
            s
            for s in detected
            if s.entity_type not in self._visible_types
            and not any(s.start < v.end and v.start < s.end for v in visible)
        ]
        spans = self._select_non_overlapping(candidates)
        # First pass: mint a surrogate per span and build the value->surrogate map
        # for the consistency sweep.
        transformations: list[Transformation] = []
        swept: dict[str, str] = {}  # raw value -> replacement, for the consistency sweep
        replacements: list[tuple[int, int, str]] = []  # (start, end, surrogate)
        for span in spans:
            surrogate, strategy = await self._replacement(span)
            transformations.append(
                Transformation(span.entity_type, span.category, strategy, surrogate)
            )
            replacements.append((span.start, span.end, surrogate))
            if strategy is not Strategy.REDACT:
                swept[span.value] = surrogate  # reversible surrogate to reuse
        # Second pass: assemble, applying the consistency sweep ONLY to the
        # original gap text between spans — never to an inserted surrogate, which
        # could equal another entity's raw value and be wrongly re-replaced
        # (collapsing two distinct entities into one).
        out: list[str] = []
        cursor = 0
        for start, end, surrogate in replacements:
            out.append(self._sweep(text[cursor:start], swept))
            out.append(surrogate)
            cursor = end
        out.append(self._sweep(text[cursor:], swept))
        return ObfuscationResult("".join(out), tuple(transformations))

    @staticmethod
    def _sweep(text: str, replacements: dict[str, str]) -> str:
        """Obfuscate any MISSED occurrence of a value already obfuscated, so an
        entity detected at least once is hidden everywhere — closing recall gaps
        for repeated values and avoiding fail-closed pre-send blocks. Word-boundary
        matching avoids replacing inside an unrelated word ("Chen" in "Chenango")."""
        for value, surrogate in sorted(replacements.items(), key=lambda kv: -len(kv[0])):
            if value and value in text:
                text = re.sub(rf"(?<!\w){re.escape(value)}(?!\w)", lambda _m, s=surrogate: s, text)
        return text

    async def _replacement(self, span: EntitySpan) -> tuple[str, Strategy]:
        if span.confidence < self._threshold_for(span.entity_type):
            # Fail-safe: typed marker (keeps category context), not vaulted.
            return redaction_marker(span.category), Strategy.REDACT
        kind = strategy_for(span.entity_type)
        if kind is Strategy.GENERALIZE:
            # Reversible token (vaulted) + a generalized descriptor (LLM context).
            token = await self._vault.obfuscate(
                span.value,
                lambda: self._strategies[Strategy.TOKENIZE].generate(
                    span.value, span.entity_type, span.category
                ),
            )
            descriptor = self._strategies[Strategy.GENERALIZE].generate(
                span.value, span.entity_type, span.category
            )
            return f"{descriptor} {token}", Strategy.GENERALIZE
        strategy = self._strategies[kind]
        surrogate = await self._vault.obfuscate(
            span.value,
            lambda: strategy.generate(span.value, span.entity_type, span.category),
        )
        return surrogate, kind
