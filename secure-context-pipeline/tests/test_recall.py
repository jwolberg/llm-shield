"""Tests for the detection recall eval (evaluation/recall.py).

Two layers:
1. Scorer logic is validated against a *fake* detector, so the math (overlap
   matching, type equivalence, precision vs. recall, expected-miss handling) is
   deterministic and independent of Presidio.
2. An integration check runs the real detector over the labeled corpus and
   asserts regression *floors* — not 100%. Recall is bounded by detector recall
   by design (docs/review-findings.md); the floors guard against a recognizer
   silently breaking, while the eval itself reports the honest current number.
"""
from __future__ import annotations

import pytest

from core.models import Category, EntitySpan
from detection.detector import PresidioDetector
from evaluation.dataset import RECALL_CORPUS, GoldEntity, LabeledRecord
from evaluation.recall import _resolve_span, score


class FakeDetector:
    """Emits a fixed span for each ``(value, entity_type)`` it finds in the text."""

    def __init__(self, emits: list[tuple[str, str]]) -> None:
        self._emits = emits

    def detect(self, text: str) -> list[EntitySpan]:
        spans: list[EntitySpan] = []
        for value, entity_type in self._emits:
            index = text.find(value)
            if index != -1:
                spans.append(
                    EntitySpan(
                        entity_type=entity_type,
                        category=Category.PII,
                        start=index,
                        end=index + len(value),
                        value=value,
                        confidence=0.9,
                    )
                )
        return spans


def _record(*entities: GoldEntity) -> tuple[LabeledRecord, ...]:
    return (LabeledRecord("t", "John Doe paid $5 via SSN 521-44-9087.", entities),)


def test_perfect_detection_scores_1() -> None:
    corpus = _record(GoldEntity("NAME", "John Doe"), GoldEntity("TRANSACTION", "$5"))
    report = score(FakeDetector([("John Doe", "NAME"), ("$5", "TRANSACTION")]), corpus)
    assert report.recall == 1.0
    assert report.precision == 1.0
    assert report.f1 == 1.0
    assert report.misses == []


def test_type_equivalence_is_not_penalised() -> None:
    # Gold says CLIENT_IDENTITY / SETTLEMENT_TERMS; detector emits NAME / TRANSACTION.
    corpus = _record(
        GoldEntity("CLIENT_IDENTITY", "John Doe"),
        GoldEntity("SETTLEMENT_TERMS", "$5"),
    )
    report = score(FakeDetector([("John Doe", "NAME"), ("$5", "TRANSACTION")]), corpus)
    assert report.recall == 1.0
    assert report.precision == 1.0


def test_missing_entity_lowers_recall_and_is_reported() -> None:
    corpus = _record(GoldEntity("NAME", "John Doe"), GoldEntity("SSN", "521-44-9087"))
    report = score(FakeDetector([("John Doe", "NAME")]), corpus)  # SSN not emitted
    assert report.recall == 0.5
    assert [m.entity_type for m in report.misses] == ["SSN"]
    assert report.by_type["SSN"].unexpected_misses == 1


def test_false_positive_lowers_precision() -> None:
    corpus = _record(GoldEntity("NAME", "John Doe"))
    # Detector emits a spurious SSN that no gold entity covers.
    report = score(FakeDetector([("John Doe", "NAME"), ("521-44-9087", "SSN")]), corpus)
    assert report.recall == 1.0
    assert report.false_positives == 1
    assert report.precision == 0.5


def test_expected_miss_excluded_from_catchable_recall() -> None:
    corpus = _record(
        GoldEntity("NAME", "John Doe"),
        GoldEntity("CASE_STRATEGY", "paid", expected_miss=True),  # never emitted
    )
    report = score(FakeDetector([("John Doe", "NAME")]), corpus)
    assert report.recall == 0.5  # overall counts the documented gap as a miss
    assert report.catchable_recall == 1.0  # the gap is excluded from the floor metric
    assert report.by_type["CASE_STRATEGY"].unexpected_misses == 0


def test_corpus_values_all_resolve() -> None:
    # Every labeled value must be locatable, or the metric is silently skewed.
    for record in RECALL_CORPUS:
        for gold in record.entities:
            start, end = _resolve_span(record.text, gold)
            assert record.text[start:end] == gold.value


@pytest.fixture(scope="module")
def detector() -> PresidioDetector:
    return PresidioDetector()


def test_real_detector_meets_recall_floors(detector: PresidioDetector) -> None:
    report = score(detector)
    # Every labeled entity was scored.
    assert report.gold_total == sum(len(r.entities) for r in RECALL_CORPUS)
    # Regression floors (with headroom below the measured baseline: precision
    # ~94%, recall ~89%, catchable recall ~97%). A recognizer breaking would
    # crater well below these.
    assert report.precision >= 0.85
    assert report.recall >= 0.80
    assert report.catchable_recall >= 0.90
