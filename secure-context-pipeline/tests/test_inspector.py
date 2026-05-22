"""P5-T2: View B transformation inspector — highlights, 0-PII assertion, restore."""
import io

from rich.console import Console

from core.models import Category, EntitySpan
from observability.inspector import payload_pii_leaks, render_transformation

ORIGINAL = "Patient John Smith, SSN 574-22-1234."
SPANS = [
    EntitySpan("NAME", Category.PII, 8, 18, "John Smith", 0.9),
    EntitySpan("SSN", Category.PII, 24, 35, "574-22-1234", 0.85),
]
CLEAN_PAYLOAD = "Patient Maria Lopez, SSN [PII_SSN_a1b2]."
LEAKY_PAYLOAD = "Patient Maria Lopez, SSN 574-22-1234."


def _render(payload: str) -> str:
    buffer = io.StringIO()
    render_transformation(
        original=ORIGINAL,
        spans=SPANS,
        obfuscated_payload=payload,
        obfuscated_response="The entry is [PII_SSN_a1b2].",
        restored="The entry is 574-22-1234.",
        console=Console(file=buffer, width=200),
    )
    return buffer.getvalue()


def test_payload_pii_leaks_detects_present_raw_value() -> None:
    assert payload_pii_leaks(LEAKY_PAYLOAD, SPANS) == ["574-22-1234"]
    assert payload_pii_leaks(CLEAN_PAYLOAD, SPANS) == []


def test_inspector_marks_privileged_and_shows_journey() -> None:
    out = _render(CLEAN_PAYLOAD)
    assert "PRIVILEGED" in out
    assert "PII_SSN_a1b2" in out  # tokenized payload + response
    assert "574-22-1234" in out  # raw value IS shown (it is in-boundary)


def test_inspector_asserts_zero_pii_on_clean_payload() -> None:
    assert "0 identifier PII in payload" in _render(CLEAN_PAYLOAD)


def test_inspector_flags_leak_when_raw_value_in_payload() -> None:
    out = _render(LEAKY_PAYLOAD)
    assert "LEAK" in out
