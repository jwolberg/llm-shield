"""Demo / test fixtures (P3-T4).

A single representative record spanning all four sensitive categories
(PII / PHI / LEGAL / FIN), with a repeated entity (the client name appears
several times — used to demonstrate in-session token consistency) and a query
that itself contains PII (the client name), so the query-obfuscation +
token-reuse path (PRD §7.5) is exercised.

``known_raw_values`` are the sensitive strings the detector reliably obfuscates;
the zero-leakage harness (P4-T2) asserts none of them appear in any outbound
payload or audit record. Values were chosen to be detectable: a realistic SSN
(Presidio rejects placeholder SSNs), deny-list diagnoses/medications, and
explicit calendar/identifier formats — see docs/implementation-notes.md.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

_DIR = Path(__file__).parent


@dataclass(frozen=True, slots=True)
class SampleCase:
    document: str
    query: str
    known_raw_values: tuple[str, ...]


def load_sample() -> SampleCase:
    document = (_DIR / "clinic_legal_record.txt").read_text(encoding="utf-8")
    return SampleCase(
        document=document,
        # No possessive: the detector captures "Margaret Chen" identically to the
        # document, so the query reuses the document's surrogate (PRD §7.5). A
        # possessive ("Margaret Chen's") would be a distinct string and mint a
        # separate surrogate — see docs/implementation-notes.md.
        query="What diagnosis and account number are on file for Margaret Chen?",
        known_raw_values=(
            "Margaret Chen",  # PII NAME (repeated)
            "03/14/1979",  # PII DOB
            "574-22-1234",  # PII SSN
            "margaret.chen@example.com",  # PII EMAIL
            "415-867-5309",  # PII PHONE
            "4471902",  # PHI MRN value
            "diabetes",  # PHI DIAGNOSIS
            "hypertension",  # PHI DIAGNOSIS
            "metformin",  # PHI MEDICATION
            "lisinopril",  # PHI MEDICATION
            "3:24-cv-01882",  # LEGAL CASE_ID
            "100244873910",  # FIN ACCOUNT_NUMBER value
            "47-6291043",  # FIN TAX_ID
        ),
    )


def sample_pdf_path() -> Path:
    """PDF rendering of the sample record (same content as the .txt fixture).

    Exercises the store's PDF text-extraction path; ``load_sample()`` values stay
    valid because extraction preserves them.
    """
    return _DIR / "clinic_legal_record.pdf"
