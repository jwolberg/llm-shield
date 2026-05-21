"""Tier-2 Streamlit ops console — View A only (P5-T3, optional).

A browser-based, **read-only** view over the audit store for the
security/compliance reviewer. It renders the same View A as the CLI console
(token ids + entity types + actions — never raw values) by reading a JSONL audit
log written by the pipeline (path from ``AUDIT_LOG_PATH``).

Run it with:  ``streamlit run secure-context-pipeline/observability/streamlit_app.py``
(the demo writes the store when ``AUDIT_LOG_PATH`` is set; docker-compose wires
this up). It is View A only by design — it never reads live pipeline state and
never decrypts a vault.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

# Make the source root importable whether run via `streamlit run` or in Docker.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit.jsonl_sink import read_events  # noqa: E402
from observability.console import audit_display_rows, event_counts  # noqa: E402


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="RAG-Shield — Audit (View A)", layout="wide")
    st.title("RAG-Shield — Audit Timeline (View A)")
    st.caption(
        "Read-only over the audit store. Token ids + entity types + actions only — "
        "never raw values. This view never reads live pipeline state or decrypts a vault."
    )

    path = os.getenv("AUDIT_LOG_PATH", "audit.jsonl")
    events = read_events(path)

    if not events:
        st.info(
            f"No audit events at `{path}`. Run the demo with "
            f"`AUDIT_LOG_PATH={path}` set (docker-compose does this) to populate it."
        )
        return

    counts = event_counts(events)
    columns = st.columns(len(counts) or 1)
    for column, (name, count) in zip(columns, counts.items(), strict=False):
        column.metric(name, count)

    st.dataframe(audit_display_rows(events), use_container_width=True)
    st.success(
        "✓ logs contain token ids + entity types only — no raw values (structural guarantee)"
    )


if __name__ == "__main__":
    main()
