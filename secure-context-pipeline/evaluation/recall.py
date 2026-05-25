"""Detection precision / recall / F1 against a labeled corpus.

Why this exists: the pre-send guard only removes what the detector *surfaces*,
so "zero PII in transit" is bounded by detector recall (docs/review-findings.md).
This harness *quantifies* that ceiling instead of hand-waving it.

What "detected" means here: a gold entity counts as recalled if the detector
returns **any** overlapping span of a compatible type, *at any confidence*. The
engine's fail-safe redacts a low-confidence detection rather than leak it, so a
surfaced entity does not leak — a true recall miss is a *zero-detection*. That is
the security-relevant recall, so we score raw ``detector.detect`` output and do
not apply the engine's threshold.

Matching:
- **Type equivalence** (``_CANONICAL``) folds labels the engine treats alike so a
  legitimate labeling choice isn't scored as wrong: ``CLIENT_IDENTITY`` is a
  ``NAME``; ``SETTLEMENT_TERMS``/``TRANSACTION`` are both monetary (the detector
  emits both candidates for one ``$``-amount; the engine keeps one).
- **Recall:** a gold span is a hit if some detected span overlaps it with the
  same canonical type. ``expected_miss`` gold (documented gaps) is reported but
  excluded from the *catchable* recall used as the regression floor.
- **Precision:** detected spans are de-duplicated by ``(start, end, canonical)``
  (collapsing the monetary double-candidate); each is a true positive if it
  overlaps a gold span of the same canonical type, else a false positive.

Run it: ``python secure-context-pipeline/evaluation/recall.py`` (or, with the
package root on the path, ``python -m evaluation.recall``).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from core.protocols import DetectorProtocol
from evaluation.dataset import RECALL_CORPUS, GoldEntity, LabeledRecord

# Labels the engine treats as the same thing; folded before matching so a
# legitimate labeling choice isn't counted as an error.
_CANONICAL: dict[str, str] = {
    "CLIENT_IDENTITY": "NAME",
    "SETTLEMENT_TERMS": "MONEY",
    "TRANSACTION": "MONEY",
}


def _canon(entity_type: str) -> str:
    return _CANONICAL.get(entity_type, entity_type)


def _overlaps(a_start: int, a_end: int, b_start: int, b_end: int) -> bool:
    return a_start < b_end and b_start < a_end


def _resolve_span(text: str, gold: GoldEntity) -> tuple[int, int]:
    """Locate a gold entity's ``occurrence``-th word-boundary match in ``text``.

    Falls back to a plain substring search (some values begin/end on non-word
    characters where the boundary anchor is too strict). Raises if the labeled
    value isn't present, so a typo in the corpus fails loudly rather than
    silently skewing the metric.
    """
    anchored = list(re.finditer(rf"(?<!\w){re.escape(gold.value)}(?!\w)", text))
    matches = anchored if len(anchored) > gold.occurrence else list(
        re.finditer(re.escape(gold.value), text)
    )
    if len(matches) <= gold.occurrence:
        raise ValueError(
            f"gold value {gold.value!r} (occurrence {gold.occurrence}) "
            f"not found in record text"
        )
    match = matches[gold.occurrence]
    return match.start(), match.end()


@dataclass(slots=True)
class TypeMetrics:
    """Per-entity-type recall accumulator."""

    entity_type: str
    gold: int = 0
    hits: int = 0
    expected_miss_gold: int = 0
    unexpected_misses: int = 0

    @property
    def recall(self) -> float:
        return self.hits / self.gold if self.gold else 1.0


@dataclass(frozen=True, slots=True)
class Miss:
    record_id: str
    entity_type: str
    value: str
    expected: bool


@dataclass(slots=True)
class RecallReport:
    by_type: dict[str, TypeMetrics] = field(default_factory=dict)
    misses: list[Miss] = field(default_factory=list)
    gold_total: int = 0
    recall_hits: int = 0
    catchable_gold: int = 0  # excludes expected_miss gold
    catchable_hits: int = 0
    true_positives: int = 0
    false_positives: int = 0

    @property
    def recall(self) -> float:
        return self.recall_hits / self.gold_total if self.gold_total else 1.0

    @property
    def catchable_recall(self) -> float:
        """Recall over entities the recognizers are *meant* to catch — the
        regression-guard number (documented gaps excluded)."""
        return self.catchable_hits / self.catchable_gold if self.catchable_gold else 1.0

    @property
    def precision(self) -> float:
        denom = self.true_positives + self.false_positives
        return self.true_positives / denom if denom else 1.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if (p + r) else 0.0


def _dedup_detected(spans: list) -> set[tuple[int, int, str]]:
    """Collapse detected spans to ``(start, end, canonical_type)`` keys so the
    monetary double-candidate (one ``$``-amount emitted as both SETTLEMENT_TERMS
    and TRANSACTION at identical offsets) counts once."""
    return {(s.start, s.end, _canon(s.entity_type)) for s in spans}


def score(
    detector: DetectorProtocol, corpus: tuple[LabeledRecord, ...] = RECALL_CORPUS
) -> RecallReport:
    report = RecallReport()
    for record in corpus:
        detected = detector.detect(record.text)
        gold_spans = [(g, *_resolve_span(record.text, g)) for g in record.entities]

        # Recall: every gold entity vs. any compatible overlapping detection.
        for gold, g_start, g_end in gold_spans:
            metrics = report.by_type.setdefault(gold.entity_type, TypeMetrics(gold.entity_type))
            metrics.gold += 1
            report.gold_total += 1
            if gold.expected_miss:
                metrics.expected_miss_gold += 1
            else:
                report.catchable_gold += 1

            hit = any(
                _canon(span.entity_type) == _canon(gold.entity_type)
                and _overlaps(g_start, g_end, span.start, span.end)
                for span in detected
            )
            if hit:
                metrics.hits += 1
                report.recall_hits += 1
                if not gold.expected_miss:
                    report.catchable_hits += 1
            else:
                report.misses.append(
                    Miss(record.record_id, gold.entity_type, gold.value, gold.expected_miss)
                )
                if not gold.expected_miss:
                    metrics.unexpected_misses += 1

        # Precision: each de-duplicated detection vs. compatible gold.
        gold_canon = [(_canon(g.entity_type), s, e) for g, s, e in gold_spans]
        for d_start, d_end, d_canon in _dedup_detected(detected):
            if any(
                d_canon == g_canon and _overlaps(d_start, d_end, g_start, g_end)
                for g_canon, g_start, g_end in gold_canon
            ):
                report.true_positives += 1
            else:
                report.false_positives += 1
    return report


def render(report: RecallReport) -> None:
    """Print a per-type table + headline metrics + the miss list (rich)."""
    from rich.console import Console
    from rich.table import Table

    console = Console()
    table = Table(title="Detection recall by entity type", title_style="bold")
    table.add_column("Entity type")
    table.add_column("Recall", justify="right")
    table.add_column("Hits / gold", justify="right")
    table.add_column("Documented gaps", justify="right")
    for entity_type in sorted(report.by_type):
        m = report.by_type[entity_type]
        recall_style = "green" if m.unexpected_misses == 0 else "red"
        table.add_row(
            entity_type,
            f"[{recall_style}]{m.recall:.0%}[/{recall_style}]",
            f"{m.hits}/{m.gold}",
            str(m.expected_miss_gold) or "-",
        )
    console.print(table)

    console.print(
        f"\n[bold]Overall[/bold]  precision={report.precision:.1%}  "
        f"recall={report.recall:.1%}  F1={report.f1:.3f}"
    )
    console.print(
        f"[bold]Catchable recall[/bold] (documented gaps excluded) = "
        f"{report.catchable_recall:.1%}  "
        f"[{report.catchable_hits}/{report.catchable_gold}]"
    )

    if report.misses:
        console.print("\n[bold]Misses[/bold] (gold entities the detector did not surface):")
        for miss in report.misses:
            tag = "[dim](documented gap)[/dim]" if miss.expected else "[red](uncovered)[/red]"
            console.print(f"  · {miss.record_id}: {miss.entity_type} {tag}")


def main() -> None:
    from detection.detector import PresidioDetector

    render(score(PresidioDetector()))


if __name__ == "__main__":
    import sys
    from pathlib import Path

    # Allow `python evaluation/recall.py` directly: put the package root (this
    # file's parent's parent) on the path so `detection.*` / `evaluation.*`
    # resolve, mirroring demo.py.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    main()
