"""Tier-2 Streamlit ops console (P5-T3 + P6-T4) — shareable, read-only, 0-PII.

Renders a demo-grade view of a pipeline run from two persisted, 0-PII artifacts:
the audit JSONL store and the run manifest (``observability/run_manifest.py``).
Sections: (1) architecture, (2) source document, (3) flow, (4) audit timeline
with tagged entities, (5) the redacted document the LLM saw, (6) round-trip
verdict.

It is **View A / shareable**: it shows only token ids + entity types + the
*obfuscated* document (already destined for an external LLM) + a round-trip
verdict — never a raw value. The raw original↔restored side-by-side is View B,
shown only in the in-process CLI and never persisted. This page never reads live
pipeline state and never decrypts a vault.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Make the source root importable whether run via `streamlit run` or in Docker.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.jsonl_sink import read_events  # noqa: E402
from observability.console import (  # noqa: E402
    audit_display_rows,
    event_counts,
    flow_rows,
    highlighted_segments,
    segments_to_html,
)
from observability.run_manifest import read_manifest  # noqa: E402

ARCHITECTURE_MD = """
**Secure context pipeline** — raw values never cross the trust boundary in a
reconstructable form:

```
upload → store(AES-256) → session vault → detect → obfuscate
       → pre-send 0-PII guard → LLM → de-obfuscate → restore
```

- **Detect → obfuscate**: PII/PHI/legal/financial entities are tokenized or
  pseudonymized; surrogates are minted/stored in a per-session encrypted vault.
- **Pre-send guard**: fail-closed check that no raw value is in the outbound payload.
- **De-obfuscate**: tokens/pseudonyms restored for the user; unknown tokens scrubbed.
- **Audit**: every step logged with token ids + types only.
"""


def _manifest_path() -> str:
    explicit = os.getenv("RUN_MANIFEST_PATH")
    if explicit:
        return explicit
    audit = os.getenv("AUDIT_LOG_PATH")
    return str(Path(audit).with_name("run_manifest.json")) if audit else "run_manifest.json"


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="RAG-Shield — Secure Context Pipeline", layout="wide")
    st.title("RAG-Shield — Secure Context Pipeline")

    manifest = read_manifest(_manifest_path())
    events = read_events(os.getenv("AUDIT_LOG_PATH", "audit.jsonl"))

    st.header("1. Architecture")
    st.markdown(ARCHITECTURE_MD)

    if manifest is None:
        st.warning(
            "No run manifest found. Run the demo with `AUDIT_LOG_PATH` "
            "(and/or `RUN_MANIFEST_PATH`) set to populate this page."
        )
    else:
        source = manifest.source
        st.header("2. Source document")
        col1, col2, col3 = st.columns(3)
        col1.metric("file", source.filename)
        col2.metric("type", source.kind)
        col3.metric("words", source.words)

        st.header("3. Flow")
        st.dataframe(flow_rows(manifest.flow), use_container_width=True)

    st.header("4. Audit timeline (View A) — tagged entities")
    if events:
        counts = event_counts(events)
        columns = st.columns(len(counts) or 1)
        for column, (name, count) in zip(columns, counts.items(), strict=False):
            column.metric(name, count)
        st.dataframe(audit_display_rows(events), use_container_width=True)
    else:
        st.info("No audit events found.")

    if manifest is not None:
        st.header("5. Redacted document (exact text sent to the LLM)")
        st.caption("Detected entities highlighted. This is 0-PII — what the external LLM received.")
        body = segments_to_html(highlighted_segments(manifest.redacted_document, manifest.tags))
        st.markdown(
            f"<div style='font-family:monospace;white-space:pre-wrap'>{body}</div>",
            unsafe_allow_html=True,
        )

        st.header("6. Round-trip verification")
        verdict = manifest.round_trip
        if verdict.matches:
            st.success(
                f"✓ restored output matches the original — {verdict.entity_count} entities, "
                f"{verdict.mismatch_count} mismatches"
            )
        else:
            st.error(
                f"✗ round-trip MISMATCH — {verdict.mismatch_count} mismatch(es) "
                f"across {verdict.entity_count} entities"
            )
        st.caption(
            "The raw original↔restored side-by-side is shown only in the in-process "
            "View B (CLI) — never persisted here."
        )

    st.divider()
    st.caption(
        "Shareable View A: token ids + entity types + the obfuscated document only — "
        "no raw values. Read-only over the audit store + 0-PII run manifest."
    )


if __name__ == "__main__":
    main()
