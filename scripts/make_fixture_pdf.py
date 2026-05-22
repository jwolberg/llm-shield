#!/usr/bin/env python3
"""Regenerate the PDF test fixture from its source .txt (dev tool, not runtime).

The PDF rendering of the clinic/legal/financial record is committed so reviewers
can exercise the store's PDF-extraction path (P6-T1). This script keeps it
reproducible: it renders the .txt line-by-line with a monospace core font and
word-wraps only at spaces, so multi-character entity values (SSN, MRN, account,
case id) are never split across lines and survive text extraction intact.

Usage (needs fpdf2, a dev-only dependency):
    python3 scripts/make_fixture_pdf.py
"""
from __future__ import annotations

from pathlib import Path

from fpdf import FPDF
from fpdf.enums import XPos, YPos

_FIXTURES = Path(__file__).resolve().parents[1] / "secure-context-pipeline" / "tests" / "fixtures"
_TXT = _FIXTURES / "clinic_legal_record.txt"
_PDF = _FIXTURES / "clinic_legal_record.pdf"

# fpdf2 core fonts are Latin-1; map the few non-Latin-1 glyphs in the source to
# ASCII. No value in the fixture's known_raw_values contains these, so extraction
# of the entities is unaffected.
_ASCII = {"—": "-", "–": "-", "’": "'", "“": '"', "”": '"', "·": "-"}


def _ascii(text: str) -> str:
    for uni, plain in _ASCII.items():
        text = text.replace(uni, plain)
    return text


def main() -> None:
    pdf = FPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()
    pdf.set_font("Courier", size=10)
    for line in _TXT.read_text(encoding="utf-8").splitlines():
        clean = _ascii(line)
        if clean.strip():
            # new_x=LMARGIN/new_y=NEXT: advance to the next line at the left
            # margin (fpdf2's default leaves the cursor at the right edge).
            pdf.multi_cell(0, 5, clean, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        else:
            pdf.ln(5)
    pdf.output(str(_PDF))
    pages = pdf.pages_count if hasattr(pdf, "pages_count") else len(pdf.pages)
    print(f"wrote {_PDF} ({pages} pages)")


if __name__ == "__main__":
    main()
