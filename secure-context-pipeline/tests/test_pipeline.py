"""P2-T2: pipeline — query/context obfuscation, token reuse, pre-send guard.

Uses a fake detector + the MockLLMClient so no spaCy/network is needed.
"""
import pytest

from core.models import TOKEN_RE, Category, EntitySpan
from pipeline.llm_client import MockLLMClient
from pipeline.pipeline import Pipeline
from pipeline.presend_check import (
    PreSendCheckError,
    PreSendDetectionError,
    assert_detected_values_obfuscated,
    assert_no_raw_values,
)
from vault.vault import SessionVault


class FakeDetector:
    """Detects configured values; ``only_in`` restricts which texts it sees."""

    def __init__(
        self,
        entities: list[tuple[str, str, Category, float]],
        only_in: set[str] | None = None,
    ) -> None:
        self._entities = entities
        self._only_in = only_in

    def detect(self, text: str) -> list[EntitySpan]:
        if self._only_in is not None and text not in self._only_in:
            return []  # simulate a detection miss on this text
        spans = []
        for value, entity_type, category, confidence in self._entities:
            start = text.find(value)
            while start != -1:
                spans.append(
                    EntitySpan(entity_type, category, start, start + len(value), value, confidence)
                )
                start = text.find(value, start + len(value))
        return spans


# --- pre-send guard (unit) -------------------------------------------------

async def test_guard_blocks_on_raw_value() -> None:
    vault = SessionVault()
    await vault.obfuscate("topsecret", lambda: "[TOK_1]")
    with pytest.raises(PreSendCheckError):
        await assert_no_raw_values("payload mentions topsecret here", vault)


async def test_guard_passes_when_only_surrogates_present() -> None:
    vault = SessionVault()
    await vault.obfuscate("topsecret", lambda: "[TOK_1]")
    await assert_no_raw_values("payload mentions [TOK_1] only", vault)  # no raise


async def test_guard_error_reports_tokens_not_raw_values() -> None:
    vault = SessionVault()
    surrogate = await vault.obfuscate("topsecret", lambda: "[TOK_1]")
    with pytest.raises(PreSendCheckError) as exc:
        await assert_no_raw_values("topsecret", vault)
    assert exc.value.leaked_tokens == [surrogate]
    assert "topsecret" not in str(exc.value)  # never echoes the raw value


# --- re-detection backstop (unit) ------------------------------------------

async def test_backstop_blocks_when_detected_value_survives() -> None:
    # Detected in the source AND still present verbatim in the payload -> block.
    detector = FakeDetector([("Jane Roe", "NAME", Category.PII, 0.9)])
    with pytest.raises(PreSendDetectionError):
        await assert_detected_values_obfuscated("Patient Jane Roe.", "Patient Jane Roe.", detector)


async def test_backstop_passes_when_detected_value_obfuscated() -> None:
    # Detected in the source but absent from the payload (obfuscated) -> pass.
    detector = FakeDetector([("Jane Roe", "NAME", Category.PII, 0.9)])
    await assert_detected_values_obfuscated("Patient Jane Roe.", "Patient [PII_NAME_x].", detector)


async def test_backstop_skips_visible_types() -> None:
    detector = FakeDetector([("diabetes", "DIAGNOSIS", Category.PHI, 0.9)])
    # A visible type kept verbatim must not be flagged.
    await assert_detected_values_obfuscated(
        "Has diabetes.", "Has diabetes.", detector, visible_types=frozenset({"DIAGNOSIS"})
    )


async def test_backstop_skips_nonvisible_overlapping_visible() -> None:
    # "Hemoglobin 11.1" mis-tagged NAME but also a visible LAB_RESULT: the engine
    # keeps it visible, so the backstop must not flag the overlapping NAME.
    detector = FakeDetector(
        [
            ("Hemoglobin 11.1", "NAME", Category.PII, 0.85),
            ("Hemoglobin 11.1", "LAB_RESULT", Category.PHI, 0.6),
        ]
    )
    await assert_detected_values_obfuscated(
        "Hemoglobin 11.1 g/dL", "Hemoglobin 11.1 g/dL", detector, frozenset({"LAB_RESULT"})
    )


async def test_backstop_ignores_substring_of_longer_word() -> None:
    # "lien" (spaCy may mis-tag it NAME) must not false-positive inside "liens".
    detector = FakeDetector([("lien", "NAME", Category.PII, 0.9)])
    await assert_detected_values_obfuscated("a lien filed", "the liens filed", detector)  # ok
    with pytest.raises(PreSendDetectionError):
        await assert_detected_values_obfuscated("a lien filed", "a lien filed", detector)


async def test_backstop_error_reports_types_not_values() -> None:
    detector = FakeDetector([("Jane Roe", "NAME", Category.PII, 0.9)])
    with pytest.raises(PreSendDetectionError) as exc:
        await assert_detected_values_obfuscated("Jane Roe", "Jane Roe", detector)
    assert exc.value.leaked_types == ["NAME"]
    assert "Jane Roe" not in str(exc.value)  # types only, never raw values


# --- pipeline --------------------------------------------------------------

def _pipeline(detector: FakeDetector, vault: SessionVault, llm: MockLLMClient) -> Pipeline:
    return Pipeline(detector=detector, vault=vault, llm=llm)


async def test_outbound_prompt_has_no_raw_values() -> None:
    vault = SessionVault()
    detector = FakeDetector([("574-22-1234", "SSN", Category.PII, 0.9)])
    captured: dict[str, str] = {}
    llm = MockLLMClient(lambda system, user: captured.setdefault("user", user) or "ok")
    result = await _pipeline(detector, vault, llm).answer(
        "Member SSN 574-22-1234 on file.", "Confirm SSN 574-22-1234?"
    )
    assert "574-22-1234" not in result.outbound_prompt
    assert "574-22-1234" not in captured["user"]


async def test_query_reuses_document_token() -> None:
    vault = SessionVault()
    detector = FakeDetector([("574-22-1234", "SSN", Category.PII, 0.9)])
    result = await _pipeline(detector, vault, MockLLMClient()).answer(
        "Member SSN 574-22-1234 on file.", "Is 574-22-1234 correct?"
    )
    context_token = TOKEN_RE.search(result.obfuscated_context)
    query_token = TOKEN_RE.search(result.obfuscated_query)
    assert context_token is not None and query_token is not None
    assert context_token.group(0) == query_token.group(0)  # same token across both


async def test_pipeline_returns_llm_answer() -> None:
    vault = SessionVault()
    detector = FakeDetector([])
    llm = MockLLMClient(lambda system, user: "the answer")
    result = await _pipeline(detector, vault, llm).answer("plain context", "plain question")
    assert result.obfuscated_answer == "the answer"


async def test_backstop_runs_per_segment_not_concatenation() -> None:
    # spaCy-style context sensitivity: "Report" reads as a NAME only in the
    # combined context+query, not in the query alone. The engine obfuscates per
    # segment, so the backstop must too — else it false-positive blocks a clean
    # send. (Detecting the concatenation would flag "Report" and raise.)
    context = "Patient on file."
    query = "Report on the patient."
    detector = FakeDetector(
        [("Report", "NAME", Category.PII, 0.9)], only_in={f"{context}\n{query}"}
    )
    result = await _pipeline(detector, SessionVault(), MockLLMClient()).answer(context, query)
    assert "Report on the patient." in result.outbound_prompt  # passed through, no block


async def test_guard_blocks_when_query_value_not_obfuscated() -> None:
    # Detector finds the name in the context but misses it in the query, so the
    # raw value would reach the LLM -> fail-closed guard must block the send.
    vault = SessionVault()
    detector = FakeDetector(
        [("Alice", "NAME", Category.PII, 0.9)], only_in={"Alice owes $500."}
    )
    pipeline = _pipeline(detector, vault, MockLLMClient())
    with pytest.raises(PreSendCheckError):
        await pipeline.answer("Alice owes $500.", "How much does Alice owe?")
