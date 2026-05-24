"""P7-T2: privileged operator console — composer layout.

Preloads the sample clinic/legal record so File Search can query it out of the
box, defaults the persona to "Physician Q&A" (which preloads a question), and
obfuscates on send with no payload leak. Skipped unless `streamlit` is installed.
"""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

# Anchor on this file's location, not cwd, so the suite passes from any directory.
APP = str(Path(__file__).resolve().parent.parent / "observability" / "operator_app.py")
RAW_SSN = "574-22-1234"  # an identifier in the preloaded record; must never hit the payload


def _send_button(at: AppTest):
    """The dark circular send button (labelled with an up-arrow)."""
    return next(b for b in at.button if b.label == "↑")


def test_loads_with_preloaded_doc_and_privileged_notice() -> None:
    at = AppTest.from_file(APP, default_timeout=90).run()
    assert not at.exception
    # Fail-loud privileged notice is present.
    assert any("PRIVILEGED" in e.value for e in at.error)
    # File Search can query the preloaded clinic/legal record without an upload.
    assert any("clinic_legal_record.pdf" in opt for sb in at.selectbox for opt in sb.options)
    # Persona defaults to Physician Q&A, with Legal Q&A and FA Q&A also available.
    persona = next(sb for sb in at.selectbox if "Physician Q&A" in sb.options)
    assert persona.value == "Physician Q&A"
    assert "Legal Q&A" in persona.options and "FA Q&A" in persona.options
    # The question box shows the selected persona's question as a placeholder.
    assert at.text_input[0].placeholder


def test_send_obfuscates_preloaded_doc_with_no_payload_leak() -> None:
    at = AppTest.from_file(APP, default_timeout=120).run()
    assert not at.exception

    _send_button(at).click().run()
    assert not at.exception
    # The outbound payload is 0-PII (the raw SSN never appears in it)...
    assert any("0 identifier PII" in s.value for s in at.success)
    payload = " ".join(c.value for c in at.code)
    assert RAW_SSN not in payload
    # ...the full round-trip is shown: payload + tokenized LLM response (two code
    # blocks), then a restored answer with no leftover tokens...
    assert len(at.code) >= 2
    restored = " ".join(i.value for i in at.info)
    assert restored
    assert "[PII_" not in restored and "[PHI_" not in restored  # tokens were restored
    # ...and the audit table rendered for this session.
    assert at.dataframe
