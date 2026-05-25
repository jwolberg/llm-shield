"""P1-T2: Presidio detector — catalog typing, required-type coverage, fail-safe.

The detector loads a spaCy model, so a module-scoped fixture shares one instance
across the tests rather than reloading it each time.
"""
import pytest

from core.models import Category, EntitySpan
from core.protocols import DetectorProtocol
from detection.detector import PresidioDetector, _normalize_name_span

# NB: Presidio invalidates well-known placeholder SSNs (e.g. 123-45-6789), so the
# fixture uses a realistic-looking value.
SAMPLE = (
    "Patient SSN 574-22-1234, email jane.doe@example.com, phone 415-867-5309. "
    "MRN: 1234567. Diagnosed with diabetes. Case No. 1:23-cv-04567 is pending. "
    "Account Number: 000123456789."
)


@pytest.fixture(scope="module")
def detector() -> PresidioDetector:
    return PresidioDetector()


def test_implements_detector_protocol(detector: PresidioDetector) -> None:
    assert isinstance(detector, DetectorProtocol)


def test_returns_entity_spans(detector: PresidioDetector) -> None:
    spans = detector.detect(SAMPLE)
    assert spans
    assert all(isinstance(s, EntitySpan) for s in spans)


def test_required_structured_types_detected(detector: PresidioDetector) -> None:
    found = {s.entity_type for s in detector.detect(SAMPLE)}
    expected = {"SSN", "EMAIL", "PHONE", "MRN", "DIAGNOSIS", "CASE_ID", "ACCOUNT_NUMBER"}
    assert expected <= found, f"missing {expected - found}; got {found}"


def test_name_detected(detector: PresidioDetector) -> None:
    found = {s.entity_type for s in detector.detect("The defendant is John Smith.")}
    assert "NAME" in found


def test_detects_lastfirst_name_dashed_mrn_and_address(detector: PresidioDetector) -> None:
    # Formats spaCy/the original recognizers missed (a lab-report style record).
    text = "Name KOWALSKI, ROBERT\nMRN MRN-2026-04518\n2842 N. Broadway St, Chicago"
    spans = detector.detect(text)
    assert any(s.entity_type == "NAME" and "KOWALSKI, ROBERT" in s.value for s in spans)
    assert any(s.entity_type == "MRN" and "MRN-2026-04518" in s.value for s in spans)
    assert any(s.entity_type == "ADDRESS" and "Broadway St" in s.value for s in spans)


def test_lastfirst_name_recognizer_ignores_lowercase_prose(detector: PresidioDetector) -> None:
    # "illness, likely" must NOT be tagged a name (case-sensitive pattern).
    spans = detector.detect("The acute illness, likely from poor intake, resolved.")
    assert not any(s.entity_type == "NAME" and "illness" in s.value for s in spans)


def test_dob_detected_via_date_mapping(detector: PresidioDetector) -> None:
    found = {s.entity_type for s in detector.detect("Date of birth: 01/15/1980.")}
    assert "DOB" in found


def test_labeled_dob_is_above_threshold(detector: PresidioDetector) -> None:
    spans = [s for s in detector.detect("DOB: 03/14/1979.") if s.entity_type == "DOB"]
    assert any(s.confidence >= 0.5 for s in spans)  # context-labeled -> generalized


def test_unlabeled_date_is_below_dob_threshold(detector: PresidioDetector) -> None:
    # A specimen/report date must not be a confident DOB, or it gets generalized
    # to a nonsensical age. Below threshold -> the engine redacts it instead.
    detected = detector.detect("Collected 2026-04-19 at the lab.")
    spans = [s for s in detected if s.entity_type == "DOB"]
    assert spans and all(s.confidence < 0.5 for s in spans)


def test_spans_carry_category_value_and_confidence(detector: PresidioDetector) -> None:
    for span in detector.detect(SAMPLE):
        assert span.category in Category
        assert SAMPLE[span.start : span.end] == span.value
        assert 0.0 <= span.confidence <= 1.0


def test_spans_sorted_by_position(detector: PresidioDetector) -> None:
    spans = detector.detect(SAMPLE)
    assert [s.start for s in spans] == sorted(s.start for s in spans)


def test_settlement_amount_detected_in_legal_context(detector: PresidioDetector) -> None:
    spans = detector.detect("The settlement was $4.2 million, paid in full.")
    assert "SETTLEMENT_TERMS" in {s.entity_type for s in spans}


def test_transaction_amount_detected_in_financial_context(detector: PresidioDetector) -> None:
    spans = detector.detect("A wire transfer of $50,000 cleared the account.")
    assert "TRANSACTION" in {s.entity_type for s in spans}


def test_lab_result_detected_by_unit_and_named_test(detector: PresidioDetector) -> None:
    found = {s.entity_type for s in detector.detect("Lab panel: glucose 180 mg/dL; A1C 7.2%.")}
    assert "LAB_RESULT" in found, f"got {found}"


def test_expanded_diagnosis_and_medication_terms_detected(detector: PresidioDetector) -> None:
    found = {
        s.entity_type
        for s in detector.detect("Diagnosed with pneumonia; medication includes gabapentin.")
    }
    assert {"DIAGNOSIS", "MEDICATION"} <= found, f"got {found}"


def test_bare_number_is_not_a_lab_result(detector: PresidioDetector) -> None:
    # Precision: an arbitrary number must not be tagged LAB_RESULT.
    spans = detector.detect("The room number is 180 on the second floor.")
    assert "LAB_RESULT" not in {s.entity_type for s in spans}


def test_out_of_catalog_detections_are_ignored(detector: PresidioDetector) -> None:
    # A bare URL is detectable by Presidio but is not in our catalog -> dropped.
    found = {s.entity_type for s in detector.detect("See https://example.com today.")}
    assert "URL" not in found


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("Margaret Chen", "Margaret Chen"),  # clean name kept
        ("Margaret Chen - Personal Injury / Disability", "Margaret Chen"),  # ragged trim
        ("Robert Lee / Plaintiff", "Robert Lee"),  # slash separator
        ("Email", None),  # common-word false positive
        ("lien", None),  # common-word false positive
        ("Associates, LLP", None),  # organization, not a person
        (" - / ", None),  # nothing left after trim
    ],
)
def test_normalize_name_span(value: str, expected: str | None) -> None:
    assert _normalize_name_span(value) == expected


def test_repeated_name_normalizes_to_one_value(detector: PresidioDetector) -> None:
    # Regression: a ragged subject-line PERSON span ("... - Personal Injury ...")
    # used to mint a second pseudonym for the same client, so the round-trip
    # restored the wrong name. Every occurrence must collapse to one value.
    text = "Re: Margaret Chen - Personal Injury / Disability Matter\nClient: Margaret Chen."
    name_values = {s.value for s in detector.detect(text) if s.entity_type == "NAME"}
    assert name_values == {"Margaret Chen"}
