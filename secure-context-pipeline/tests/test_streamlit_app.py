"""P6-T4: the expanded Streamlit console renders all six sections, 0-PII.

Skipped unless `streamlit` is installed (it's an optional [observability] extra).
"""
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

from streamlit.testing.v1 import AppTest  # noqa: E402

from audit import events as audit_events  # noqa: E402
from audit.jsonl_sink import JsonlAuditLog  # noqa: E402
from observability.run_manifest import (  # noqa: E402
    FlowStep,
    RoundTrip,
    SourceDoc,
    build_manifest,
    write_manifest,
)

# Anchor on this file's location, not cwd, so the suite passes from any directory.
APP = str(Path(__file__).resolve().parent.parent / "observability" / "streamlit_app.py")
REDACTED = "Client Maria Lopez, SSN [PII_SSN_a1b2], dx [PHI_DIAGNOSIS_c3]."
RAW = "574-22-1234"  # the value behind [PII_SSN_a1b2]; must never appear on the page


async def _write_audit(path) -> None:
    sink = JsonlAuditLog(path)
    await sink.log(audit_events.entity_obfuscated("sess1234", "SSN", "[PII_SSN_a1b2]"))
    await sink.log(audit_events.token_injected_to_llm("sess1234", "[PII_SSN_a1b2]"))


def _write_manifest(path) -> None:
    manifest = build_manifest(
        session_id="sess1234",
        source=SourceDoc("clinic_legal_record.pdf", ".pdf", 766, 103),
        redacted_document=REDACTED,
        outbound_payload=f"Context:\n{REDACTED}\n\nQuestion: q",
        surrogates=[("NAME", "PII", "Maria Lopez"), ("SSN", "PII", "[PII_SSN_a1b2]")],
        round_trip=RoundTrip(matches=True, entity_count=2, mismatch_count=0),
        flow=[FlowStep("pre-send guard", "0 PII", True)],
        forbidden_raw_values=[RAW],
    )
    write_manifest(manifest, path)


async def test_console_renders_six_sections_with_no_raw_values(tmp_path, monkeypatch) -> None:
    audit_path = tmp_path / "audit.jsonl"
    manifest_path = tmp_path / "run_manifest.json"
    await _write_audit(audit_path)
    _write_manifest(manifest_path)
    monkeypatch.setenv("AUDIT_LOG_PATH", str(audit_path))
    monkeypatch.setenv("RUN_MANIFEST_PATH", str(manifest_path))

    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception

    # Nav moved to the sidebar (one section at a time, replacing horizontal tabs);
    # all six sections are still reachable.
    options = " | ".join(at.radio[0].options)
    for name in ("Architecture", "Source", "Flow", "Audit", "Redacted", "Round-trip"):
        assert name in options, f"missing section: {name}"

    def _page_text(app) -> str:
        kinds = ("title", "header", "markdown", "caption", "success", "error", "info", "warning")
        text = " ".join(
            str(getattr(el, "value", "")) for kind in kinds for el in getattr(app, kind)
        )
        return text + " ".join(str(df.value) for df in app.dataframe)

    # Round-trip verdict renders when its section is selected — and carries no raw value.
    at.radio[0].set_value("6 · Round-trip").run()
    assert not at.exception
    assert any("matches the original" in s.value for s in at.success)
    assert RAW not in _page_text(at)

    # The redacted section shows the obfuscated document — still 0 raw values.
    at.radio[0].set_value("5 · Redacted doc").run()
    assert not at.exception
    assert RAW not in _page_text(at)
