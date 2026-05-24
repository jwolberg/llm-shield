#!/usr/bin/env python3
"""Regenerate the bundled sample PDFs from their source .txt files (dev tool, not
runtime).

The PDFs are committed so reviewers can exercise the store's PDF-extraction path
and pick from realistic sample documents in the Operator Console. This script
keeps them reproducible: it renders each .txt line-by-line with a monospace core
font and word-wraps only at spaces, so multi-character entity values (SSN, MRN,
account, case id) are never split across lines and survive text extraction intact.

Sources (all in secure-context-pipeline/tests/fixtures/):
  - clinic_legal_record.txt      -> clinic_legal_record.pdf      (clinic/legal/PHI)
  - legal_settlement_record.txt  -> legal_settlement_record.pdf  (10-page legal doc)
  - financial_portfolio_review.txt -> financial_portfolio_review.pdf (6-page FIN report)

Usage (needs fpdf2, a dev-only dependency):
    python3 scripts/make_fixture_pdf.py
"""
from __future__ import annotations

from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

_FIXTURES = Path(__file__).resolve().parents[1] / "secure-context-pipeline" / "tests" / "fixtures"

# Source .txt (committed) -> rendered .pdf (committed). One entry per sample doc.
_DOCS = (
    "clinic_legal_record",
    "legal_settlement_record",
    "financial_portfolio_review",
)

# fpdf2 core fonts are Latin-1; map the few non-Latin-1 glyphs in the sources to
# ASCII. No entity value in the fixtures contains these, so extraction is unaffected.
_ASCII = {"—": "-", "–": "-", "’": "'", "“": '"', "”": '"', "·": "-"}


def _ascii(text: str) -> str:
    for uni, plain in _ASCII.items():
        text = text.replace(uni, plain)
    return text


def _render(txt: Path, pdf_path: Path) -> int:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Courier", size=10)
    for line in txt.read_text(encoding="utf-8").splitlines():
        clean = _ascii(line)
        if clean.strip():
            # new_x=LMARGIN/new_y=NEXT: advance to the next line at the left
            # margin (fpdf2's default leaves the cursor at the right edge).
            pdf.multi_cell(0, 5, clean, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        else:
            pdf.ln(5)
    pdf.output(str(pdf_path))
    return pdf.pages_count if hasattr(pdf, "pages_count") else len(pdf.pages)


def main() -> None:
    for stem in _DOCS:
        pages = _render(_FIXTURES / f"{stem}.txt", _FIXTURES / f"{stem}.pdf")
        print(f"wrote {stem}.pdf ({pages} pages)")


if __name__ == "__main__":
    main()
