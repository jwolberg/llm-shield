"""P7-T2: privileged operator console — loads, lists stored docs, obfuscates.

Skipped unless `streamlit` is installed (optional [observability] extra).
"""
import asyncio
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

from audit.audit_log import AuditLog  # noqa: E402
from pipeline.session import SessionManager  # noqa: E402
from store.store import SecureDocumentStore  # noqa: E402

# Anchor on this file's location, not cwd, so the suite passes from any directory.
APP = str(Path(__file__).resolve().parent.parent / "observability" / "operator_app.py")
DOC = b"Client James Smith, SSN 574-22-1234, diagnosed with diabetes."


def _seeded_app() -> AppTest:
    store, sessions = SecureDocumentStore(), SessionManager()
    session = asyncio.run(sessions.login("operator"))
    asyncio.run(store.put("operator", "record.txt", DOC))
    at = AppTest.from_file(APP, default_timeout=60)
    at.session_state["store"] = store
    at.session_state["sessions"] = sessions
    at.session_state["session"] = session
    at.session_state["audit"] = AuditLog()
    at.session_state["seen_uploads"] = set()
    at.session_state["result"] = None
    return at


def test_loads_empty_state_with_privileged_banner() -> None:
    at = AppTest.from_file(APP, default_timeout=60).run()
    assert not at.exception
    assert any("PRIVILEGED" in e.value for e in at.error)  # in-boundary warning
    assert any("Upload a document" in i.value for i in at.info)


def test_lists_stored_doc_then_obfuscates_with_no_payload_leak() -> None:
    at = _seeded_app().run()
    assert not at.exception
    assert "record.txt" in at.selectbox[0].options
    # Persona selector + domain-question dropdown render (doc, persona, question).
    assert len(at.selectbox) >= 3
    assert any("Physician" in opt for opt in at.selectbox[1].options)

    at.button[0].click().run()
    assert not at.exception
    # The outbound payload is 0-PII (the raw SSN never appears in it)...
    assert any("0 identifier PII" in s.value for s in at.success)
    payload = " ".join(c.value for c in at.code)
    assert "574-22-1234" not in payload
    # ...the full round-trip is shown: payload + tokenized LLM response (two code
    # blocks), then a restored answer with no leftover tokens...
    assert len(at.code) >= 2
    restored = " ".join(i.value for i in at.info)
    assert restored
    assert "[PII_" not in restored and "[PHI_" not in restored  # tokens were restored
    # ...and the audit table rendered for this session.
    assert at.dataframe
