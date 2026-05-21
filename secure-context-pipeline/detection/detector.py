"""Presidio-backed entity detector (P1-T2).

Wraps a Presidio ``AnalyzerEngine`` (spaCy NLP) plus our custom recognizers and
returns ``EntitySpan``s typed against the catalog (PRD §7.2). Detection is
synchronous and CPU-bound by design (see core/protocols.py); the pipeline
offloads it to an executor.

Fail-safe note (PRD §8): the detector returns **every** detection with its
confidence score and does **not** silently drop low-confidence ones — dropping
would let a borderline entity survive as raw text. Surfacing them lets the
obfuscation engine (P1-T4) redact anything below the per-entity threshold.
"""
from __future__ import annotations

from functools import cached_property

from presidio_analyzer import AnalyzerEngine
from presidio_analyzer.nlp_engine import NlpEngineProvider

from core.models import Category, EntitySpan
from detection.config import category_for
from detection.recognizers import (
    BUILTIN_ENTITIES,
    BUILTIN_LABEL_MAP,
    build_custom_recognizers,
)

_DEFAULT_MODEL = "en_core_web_sm"


def _build_analyzer(model_name: str) -> AnalyzerEngine:
    provider = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": model_name}],
        }
    )
    analyzer = AnalyzerEngine(
        nlp_engine=provider.create_engine(), supported_languages=["en"]
    )
    for recognizer in build_custom_recognizers():
        analyzer.registry.add_recognizer(recognizer)
    return analyzer


class PresidioDetector:
    """Implements ``core.protocols.DetectorProtocol``.

    The analyzer (and its spaCy model) is loaded lazily on first ``detect`` so
    constructing a detector is cheap and import-time stays fast.
    """

    def __init__(self, model_name: str = _DEFAULT_MODEL, language: str = "en") -> None:
        self._model_name = model_name
        self._language = language

    @cached_property
    def _analyzer(self) -> AnalyzerEngine:
        return _build_analyzer(self._model_name)

    @property
    def _entities(self) -> list[str]:
        # Built-in Presidio labels we care about + our custom catalog labels.
        custom = [r.supported_entities[0] for r in build_custom_recognizers()]
        return list(BUILTIN_ENTITIES) + custom

    def detect(self, text: str) -> list[EntitySpan]:
        results = self._analyzer.analyze(
            text=text, language=self._language, entities=self._entities
        )
        spans: list[EntitySpan] = []
        for result in results:
            entity_type = BUILTIN_LABEL_MAP.get(result.entity_type, result.entity_type)
            category: Category | None = category_for(entity_type)
            if category is None:
                continue  # Presidio found something outside our catalog — ignore.
            spans.append(
                EntitySpan(
                    entity_type=entity_type,
                    category=category,
                    start=result.start,
                    end=result.end,
                    value=text[result.start : result.end],
                    confidence=result.score,
                )
            )
        spans.sort(key=lambda s: s.start)
        return spans
