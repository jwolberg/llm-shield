"""Demo / test fixtures (P3-T4).

A single representative record spanning all four sensitive categories
(PII / PHI / LEGAL / FIN), with a repeated entity (the client name appears
several times — used to demonstrate in-session token consistency) and a query
that itself contains PII (the client name), so the query-obfuscation +
token-reuse path (PRD §7.5) is exercised.

Sensitive strings are split into ``known_identifiers`` (HIPAA identifiers that
must never leave the boundary — leak checks assert their absence in outbound
payloads + audit records) and ``clinical_facts`` (de-identified diagnoses /
medications, **visible by policy** since Phase 9 — they are not among HIPAA's 18
identifiers; see docs/implementation-notes.md). ``known_raw_values`` combines
both, for extraction/restoration checks. Values were chosen to be detectable: a
realistic SSN (Presidio rejects placeholder SSNs), deny-list diagnoses/
medications, and explicit calendar/identifier formats.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

_DIR = Path(__file__).parent


@dataclass(frozen=True, slots=True)
class SampleCase:
    document: str
    query: str
    known_identifiers: tuple[str, ...]  # must NEVER leave the boundary (leak checks)
    clinical_facts: tuple[str, ...]  # de-identified facts — visible by policy (Phase 9)

    @property
    def known_raw_values(self) -> tuple[str, ...]:
        """All sensitive strings (identifiers + clinical facts). Use for extraction
        / restoration checks; outbound + audit leak checks must use
        ``known_identifiers`` (clinical facts are visible by policy)."""
        return self.known_identifiers + self.clinical_facts


def load_sample() -> SampleCase:
    document = (_DIR / "clinic_legal_record.txt").read_text(encoding="utf-8")
    return SampleCase(
        document=document,
        # No possessive: the detector captures "Margaret Chen" identically to the
        # document, so the query reuses the document's surrogate (PRD §7.5). A
        # possessive ("Margaret Chen's") would be a distinct string and mint a
        # separate surrogate — see docs/implementation-notes.md.
        query="What diagnosis and account number are on file for Margaret Chen?",
        known_identifiers=(
            "Margaret Chen",  # PII NAME (repeated)
            "03/14/1979",  # PII DOB
            "574-22-1234",  # PII SSN
            "margaret.chen@example.com",  # PII EMAIL
            "415-867-5309",  # PII PHONE
            "4471902",  # PHI MRN value
            "3:24-cv-01882",  # LEGAL CASE_ID
            "100244873910",  # FIN ACCOUNT_NUMBER value
            "47-6291043",  # FIN TAX_ID
        ),
        clinical_facts=(
            "diabetes",  # PHI DIAGNOSIS — de-identified, visible by policy
            "hypertension",  # PHI DIAGNOSIS
            "metformin",  # PHI MEDICATION
            "lisinopril",  # PHI MEDICATION
        ),
    )


def sample_pdf_path() -> Path:
    """PDF rendering of the sample record (same content as the .txt fixture).

    Exercises the store's PDF text-extraction path; ``load_sample()`` values stay
    valid because extraction preserves them.
    """
    return _DIR / "clinic_legal_record.pdf"


def legal_pdf_path() -> Path:
    """A 10-page litigation settlement agreement (fictional). Spans LEGAL/PII/FIN
    entities — case id, party names, SSN, addresses, escrow account, tax id.
    Regenerate from its .txt with ``scripts/make_fixture_pdf.py``."""
    return _DIR / "legal_settlement_record.pdf"


def financial_pdf_path() -> Path:
    """A 6-page client portfolio review (fictional). Spans FIN/PII entities —
    account numbers, tax id (EIN), SSN, balances, transactions, advisor name.
    Regenerate from its .txt with ``scripts/make_fixture_pdf.py``."""
    return _DIR / "financial_portfolio_review.pdf"


# (filename, loader) pairs for every bundled sample PDF — used to preload the
# Operator Console's File Search. clinic_legal_record stays first (default pick).
SAMPLE_PDFS: tuple[tuple[str, Callable[[], Path]], ...] = (
    ("clinic_legal_record.pdf", sample_pdf_path),
    ("legal_settlement_record.pdf", legal_pdf_path),
    ("financial_portfolio_review.pdf", financial_pdf_path),
)
