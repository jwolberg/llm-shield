"""P1-T4: obfuscation engine — strategy selection, vault consistency, fail-safe.

Uses a fake detector with canned spans (real spaCy detection is exercised in
test_detector.py) plus the real SessionVault and strategies, so these tests are
fast and deterministic.
"""
import pytest

from core.models import Category, EntitySpan, Strategy
from detection.detector import PresidioDetector
from obfuscation.engine.engine import ObfuscationEngine, redaction_marker
from vault.vault import SessionVault


class FakeDetector:
    """Builds EntitySpans by locating each (value, type) in the text."""

    def __init__(self, entities: list[tuple[str, str, Category, float]]) -> None:
        self._entities = entities

    def detect(self, text: str) -> list[EntitySpan]:
        spans = []
        for value, entity_type, category, confidence in self._entities:
            start = text.find(value)
            while start != -1:  # every occurrence, so consistency is testable
                spans.append(
                    EntitySpan(
                        entity_type=entity_type,
                        category=category,
                        start=start,
                        end=start + len(value),
                        value=value,
                        confidence=confidence,
                    )
                )
                start = text.find(value, start + len(value))
        return spans


class _FixedPseudonyms:
    """Deterministic pseudonym strategy so surrogate collisions are reproducible."""

    def __init__(self, mapping: dict[str, str]) -> None:
        self._mapping = mapping

    def generate(self, value: str, entity_type: str, category: Category) -> str:
        return self._mapping[value]


def _engine(entities: list[tuple[str, str, Category, float]]) -> ObfuscationEngine:
    return ObfuscationEngine(FakeDetector(entities), SessionVault())


async def test_raw_values_absent_from_output() -> None:
    text = "John Smith, SSN 574-22-1234."
    engine = _engine(
        [("John Smith", "NAME", Category.PII, 0.9), ("574-22-1234", "SSN", Category.PII, 0.85)]
    )
    result = await engine.obfuscate(text)
    assert "John Smith" not in result.text
    assert "574-22-1234" not in result.text


async def test_tokenize_strategy_produces_token_format() -> None:
    engine = _engine([("574-22-1234", "SSN", Category.PII, 0.85)])
    result = await engine.obfuscate("SSN 574-22-1234")
    assert "[PII_SSN_" in result.text
    assert result.transformations[0].strategy is Strategy.TOKENIZE


async def test_pseudonymize_strategy_for_name() -> None:
    engine = _engine([("John Smith", "NAME", Category.PII, 0.9)])
    result = await engine.obfuscate("John Smith")
    assert result.transformations[0].strategy is Strategy.PSEUDONYMIZE
    assert "John Smith" not in result.text
    assert "[PII_NAME_" not in result.text  # pseudonym, not a token


async def test_same_value_same_surrogate_in_session() -> None:
    text = "John Smith met John Smith again."
    engine = _engine([("John Smith", "NAME", Category.PII, 0.9)])
    result = await engine.obfuscate(text)
    # Both occurrences replaced by the identical surrogate (assert on the
    # transformations, not a fragile string split — a random pseudonym could
    # itself contain " met "/" again.").
    assert "John Smith" not in result.text
    surrogates = {t.surrogate for t in result.transformations}
    assert len(surrogates) == 1  # one consistent surrogate for both occurrences


async def test_low_confidence_is_redacted_with_typed_marker_and_not_vaulted() -> None:
    vault = SessionVault()
    engine = ObfuscationEngine(
        FakeDetector([("Bob Jones", "NAME", Category.PII, 0.2)]), vault
    )
    result = await engine.obfuscate("Bob Jones")
    assert result.text == redaction_marker(Category.PII) == "[REDACTED_PII]"  # #4 typed
    assert result.transformations[0].strategy is Strategy.REDACT
    assert await vault.restore(result.text) is None  # never stored


async def test_generalize_emits_descriptor_plus_reversible_token() -> None:
    # #1/B1: DOB -> "a N-year-old [PII_DOB_xx]" — context for the LLM, and the
    # embedded token restores to the exact value (reversible).
    from core.models import TOKEN_RE

    vault = SessionVault()
    engine = ObfuscationEngine(FakeDetector([("03/14/1979", "DOB", Category.PII, 0.9)]), vault)
    result = await engine.obfuscate("DOB 03/14/1979.")
    assert "year-old" in result.text  # generalized descriptor present
    assert "03/14/1979" not in result.text  # raw value hidden (0-PII)
    assert result.transformations[0].strategy is Strategy.GENERALIZE
    token = TOKEN_RE.search(result.text).group(0)
    assert await vault.restore(token) == "03/14/1979"  # reversible


async def test_visible_types_are_left_in_place() -> None:
    # #2: a "visible" entity type is kept as a fact (not obfuscated), while other
    # entities in the same text are still obfuscated.
    text = "Patient has diabetes; SSN 574-22-1234."
    engine = ObfuscationEngine(
        FakeDetector(
            [
                ("diabetes", "DIAGNOSIS", Category.PHI, 0.9),
                ("574-22-1234", "SSN", Category.PII, 0.9),
            ]
        ),
        SessionVault(),
        visible_types=frozenset({"DIAGNOSIS"}),
    )
    result = await engine.obfuscate(text)
    assert "diabetes" in result.text  # kept visible (the clinical fact)
    assert "574-22-1234" not in result.text  # identity still obfuscated
    assert all(t.entity_type != "DIAGNOSIS" for t in result.transformations)  # not transformed


async def test_offline_roundtrip_restore() -> None:
    vault = SessionVault()
    engine = ObfuscationEngine(
        FakeDetector([("574-22-1234", "SSN", Category.PII, 0.85)]), vault
    )
    result = await engine.obfuscate("SSN 574-22-1234")
    token = result.transformations[0].surrogate
    assert await vault.restore(token) == "574-22-1234"


async def test_overlapping_spans_resolved() -> None:
    # Two overlapping detections for the same region; output stays well-formed.
    text = "Case No. 1:23-cv-04567 filed."
    engine = _engine(
        [
            ("Case No. 1:23-cv-04567", "CASE_ID", Category.LEGAL, 0.75),
            ("1:23-cv-04567", "CASE_ID", Category.LEGAL, 0.8),
        ]
    )
    result = await engine.obfuscate(text)
    assert "1:23-cv-04567" not in result.text
    assert result.text.startswith("Case No. [LEGAL_CASE_ID_")
    assert result.text.endswith(" filed.")
    assert len(result.transformations) == 1  # overlap collapsed to one


async def test_consistency_sweep_obfuscates_missed_repeats() -> None:
    # Detector finds the name only once; the engine must still hide every other
    # occurrence (so a repeated entity can't leak / trip the pre-send guard).
    class OnceDetector:
        def detect(self, text: str):
            i = text.find("Robert Chang")
            if i == -1:
                return []
            return [EntitySpan("NAME", Category.PII, i, i + 12, "Robert Chang", 0.9)]

    vault = SessionVault()
    engine = ObfuscationEngine(OnceDetector(), vault)
    result = await engine.obfuscate("Robert Chang met Robert Chang and Robert Chang's lawyer.")
    assert "Robert Chang" not in result.text  # all occurrences obfuscated
    assert await vault.find_leaks(result.text) == []  # pre-send guard would pass


async def test_sweep_respects_word_boundaries() -> None:
    class OnceDetector:
        def detect(self, text: str):
            i = text.find("Chen")
            return [EntitySpan("NAME", Category.PII, i, i + 4, "Chen", 0.9)] if i != -1 else []

    result = await ObfuscationEngine(OnceDetector(), SessionVault()).obfuscate(
        "Chen lives near Chenango Lake."
    )
    assert "Chenango" in result.text  # not corrupted by the sweep


async def test_visible_fact_wins_overlap_not_pseudonymized() -> None:
    # A clinical fact mis-read as a NAME (spaCy reading "Hemoglobin 11.1" as a
    # person) must stay visible, not get pseudonymized away.
    engine = ObfuscationEngine(
        FakeDetector(
            [
                ("Hemoglobin 11.1", "NAME", Category.PII, 0.85),
                ("Hemoglobin 11.1", "LAB_RESULT", Category.PHI, 0.6),
            ]
        ),
        SessionVault(),
        visible_types=frozenset({"LAB_RESULT"}),
    )
    result = await engine.obfuscate("Hemoglobin 11.1 g/dL")
    assert "Hemoglobin 11.1" in result.text  # kept visible
    assert result.transformations == ()  # not obfuscated as a NAME


async def test_surrogate_value_collision_keeps_entities_distinct() -> None:
    # Regression: entity A's surrogate equals entity B's raw value. The sweep
    # must NOT re-replace the inserted surrogate (which collapsed two distinct
    # people into one), and the full round-trip must reproduce the original.
    from deobfuscation.deobfuscator import Deobfuscator

    vault = SessionVault()
    engine = ObfuscationEngine(
        FakeDetector([("Bob", "NAME", Category.PII, 0.9), ("Carol", "NAME", Category.PII, 0.9)]),
        vault,
        strategies={Strategy.PSEUDONYMIZE: _FixedPseudonyms({"Bob": "Carol", "Carol": "Dave"})},
    )
    result = await engine.obfuscate("Bob met Carol.")
    assert result.text == "Carol met Dave."  # inserted "Carol" not re-swept to "Dave"
    restored = await Deobfuscator().restore(result.text, vault)
    assert restored == "Bob met Carol."  # both entities restored distinctly


async def test_same_value_different_token_across_sessions() -> None:
    # Q6 / "irreversible across sessions": the same value yields a DIFFERENT
    # surrogate in a fresh session (per-session vault + CSPRNG mint), so tokens
    # carry no cross-session meaning — no linkage / frequency analysis.
    spans = [("574-22-1234", "SSN", Category.PII, 0.9)]
    a = await _engine(spans).obfuscate("SSN 574-22-1234")
    b = await _engine(spans).obfuscate("SSN 574-22-1234")
    assert a.transformations[0].surrogate != b.transformations[0].surrogate


async def test_text_without_entities_unchanged() -> None:
    engine = _engine([])
    result = await engine.obfuscate("Nothing sensitive here.")
    assert result.text == "Nothing sensitive here."
    assert result.transformations == ()


@pytest.fixture(scope="module")
def real_detector() -> PresidioDetector:
    return PresidioDetector()


async def test_offline_roundtrip_with_real_detector(real_detector: PresidioDetector) -> None:
    """Phase 1 exit criterion: obfuscate -> restore works offline (no LLM)."""
    vault = SessionVault()
    engine = ObfuscationEngine(real_detector, vault)
    text = (
        "SSN 574-22-1234, MRN: 1234567, email jane.doe@clinic.org, "
        "Case No. 1:23-cv-04567."
    )
    result = await engine.obfuscate(text)
    # Reliable regex/validated detections must not leak as raw text.
    for raw in ("574-22-1234", "1234567", "jane.doe@clinic.org", "1:23-cv-04567"):
        assert raw not in result.text, f"leaked: {raw}"
    # Every vaulted surrogate restores to its original value within the session.
    for transform in result.transformations:
        if transform.strategy is not Strategy.REDACT:
            assert await vault.restore(transform.surrogate) is not None
