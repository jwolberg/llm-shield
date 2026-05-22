"""P3-T4: fixtures cover the required entity types and obfuscate cleanly."""
import pytest

from detection.config import REQUIRED_MINIMUM
from detection.detector import PresidioDetector
from obfuscation.engine.engine import ObfuscationEngine
from store.extract import extract_text
from tests.fixtures import load_sample, sample_pdf_path
from vault.vault import SessionVault


@pytest.fixture(scope="module")
def detector() -> PresidioDetector:
    return PresidioDetector()


def test_sample_has_document_and_pii_query() -> None:
    sample = load_sample()
    assert sample.document.strip()
    assert "Margaret Chen" in sample.query  # query itself carries PII


def test_repeated_entity_present() -> None:
    # The client name appears multiple times -> exercises token consistency.
    assert load_sample().document.count("Margaret Chen") >= 3


def test_document_covers_required_minimum(detector: PresidioDetector) -> None:
    found = {span.entity_type for span in detector.detect(load_sample().document)}
    assert REQUIRED_MINIMUM <= found, f"fixture misses {REQUIRED_MINIMUM - found}"


async def test_obfuscation_removes_all_identifiers(detector: PresidioDetector) -> None:
    # Clinical facts are visible by policy (Phase 9); identifiers must be removed.
    sample = load_sample()
    result = await ObfuscationEngine(detector, SessionVault()).obfuscate(sample.document)
    leaked = [value for value in sample.known_identifiers if value in result.text]
    assert leaked == [], f"identifiers survived obfuscation: {leaked}"


async def test_clinical_facts_visible_by_default(detector: PresidioDetector) -> None:
    # Phase 9: de-identified clinical facts (not HIPAA identifiers) stay visible
    # for LLM reasoning, while identity is still removed.
    sample = load_sample()
    result = await ObfuscationEngine(detector, SessionVault()).obfuscate(sample.document)
    assert "diabetes" in result.text and "metformin" in result.text  # facts kept
    assert "Margaret Chen" not in result.text  # identity still obfuscated


def test_pdf_fixture_extracts_and_covers_required_minimum(detector: PresidioDetector) -> None:
    text = extract_text("clinic_legal_record.pdf", sample_pdf_path().read_bytes())
    sample = load_sample()
    assert [v for v in sample.known_raw_values if v not in text] == []  # values survive
    found = {span.entity_type for span in detector.detect(text)}
    assert REQUIRED_MINIMUM <= found, f"PDF source misses {REQUIRED_MINIMUM - found}"
