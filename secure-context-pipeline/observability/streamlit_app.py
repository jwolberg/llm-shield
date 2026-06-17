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
from observability.theme import (  # noqa: E402
    inject_styles,
    render_entity_legend,
    render_hero,
    render_sidebar_brand,
)

ARCHITECTURE_MD = """
### Overview

**LLM-Shield** is a **reversible de-identification gateway**. It lets professionals
(physicians, attorneys, advisors) use a powerful **external** LLM on their most
sensitive documents while guaranteeing — *technically*, not by contract — that raw
identifiers **never cross the trust boundary in a reconstructable form**. It
detects PII/PHI/legal/financial entities, obfuscates them behind a session-scoped
reversible vault, sends only obfuscated context + query to the model, then restores
the answer for the user — auditing every step.

### This is middleware, not a chatbot

LLM-Shield is a **drop-in security layer that sits *between* a document store and
any external LLM** — not a RAG application. Documents in → a correct, restored
answer out, with every transformation audited. The LLM is a swappable backend
behind an adapter; the value is the *boundary*, not the model.
"""

# Vertical pipeline + observability diagram (monospace).
ARCHITECTURE_DIAGRAM = """\
TRUST BOUNDARY  (your infrastructure — raw values never leave reconstructable)
──────────────────────────────────────────────────────────────────────────────
   Upload  (PDF / DOCX / TXT)
        │
        ▼
   Secure Store          AES-256-GCM at rest · per-user key (mock KMS)
        │
        ▼
   Session Vault         per-session key · reversible · purged on logout
        │
        ▼
   Detect                Presidio / spaCy → typed entity spans + confidence
        │
        ▼
   Obfuscate             tokenize · pseudonymize · generalize · redact
        │                (clinical facts kept VISIBLE — HIPAA Safe Harbor)
        ▼
   Pre-send 0-PII guard  fail-closed: vault check + independent re-detect
        │
        ▼ ── obfuscated context + query ─────────────►  EXTERNAL LLM
        │                                                    │
   De-obfuscate  ◄──────────── tokenized response ───────────┘
        │                restore values · scrub unknown tokens
        ▼
   Restored answer  →  user
──────────────────────────────────────────────────────────────────────────────
OBSERVABILITY  (0-PII, read-only)
   • Audit log      every step → token ids + entity types only   ◄─ THIS CONSOLE (View A)
   • Run manifest   redacted doc + per-stage flow + round-trip verdict  (powers this console)
   • View B (CLI)   in-process original↔restored inspector — never persisted
"""


def _manifest_path() -> str:
    explicit = os.getenv("RUN_MANIFEST_PATH")
    if explicit:
        return explicit
    audit = os.getenv("AUDIT_LOG_PATH")
    return str(Path(audit).with_name("run_manifest.json")) if audit else "run_manifest.json"


NO_MANIFEST_MSG = (
    "No run manifest found. From the repo root run "
    "`AUDIT_LOG_PATH=audit.jsonl python demo.py` first, then start this console "
    "with the same env var "
    "(`AUDIT_LOG_PATH=audit.jsonl streamlit run "
    "secure-context-pipeline/observability/streamlit_app.py`)."
)

# Audit table height: ~20 visible rows (+ header) at Streamlit's ~35px row height.
_AUDIT_ROWS_VISIBLE = 20
_AUDIT_TABLE_HEIGHT = (_AUDIT_ROWS_VISIBLE + 1) * 35 + 3

TAB_LABELS = (
    "1 · Architecture",
    "2 · Source",
    "3 · Flow",
    "4 · Audit (View A)",
    "5 · Redacted doc",
    "6 · Round-trip",
)

# Per-section hero subtitle: a one-line takeaway so a reviewer knows what the
# current page proves, rather than one generic line repeated everywhere.
SECTION_SUBTITLES = {
    TAB_LABELS[0]: (
        "A reversible de-identification gateway — raw PII/PHI/privileged content "
        "never reaches the external LLM in a recoverable form."
    ),
    TAB_LABELS[1]: (
        "The document behind this run — name, type, and size only; its contents "
        "stay encrypted at rest."
    ),
    TAB_LABELS[2]: (
        "The full pipeline, stage by stage: detect → obfuscate → pre-send guard → "
        "LLM → restore, each step checked."
    ),
    TAB_LABELS[3]: (
        "The compliance evidence — every transformation logged as token ids + "
        "entity types only, never a raw value."
    ),
    TAB_LABELS[4]: (
        "The exact 0-PII payload the LLM received, detected entities highlighted — "
        "no raw identifier crossed the boundary."
    ),
    TAB_LABELS[5]: (
        "Proof the answer was restored faithfully — real values re-inserted for the "
        "user, 0 mismatches, within the latency budget."
    ),
}


def main() -> None:
    import streamlit as st

    st.set_page_config(page_title="LLM-Shield — Secure Context Pipeline", layout="wide")
    inject_styles(st)

    # Two views share this app: the read-only audit (default) and the Operator
    # Console, reached via "+ New Chat". (Demo-only: this merges the otherwise
    # separate shareable/privileged surfaces into one process — see PRD §7.9.)
    st.session_state.setdefault("view", "audit")

    def _go_operator() -> None:
        st.session_state["view"] = "operator"

    def _go_audit() -> None:
        st.session_state["view"] = "audit"

    # Nav lives in the beige sidebar (white main panel).
    render_sidebar_brand(st)
    st.sidebar.button("✛  New Chat", key="new_chat", on_click=_go_operator)
    st.sidebar.markdown('<div class="rs-navlabel">Sections</div>', unsafe_allow_html=True)
    # Selecting a section returns to the audit view.
    section = st.sidebar.radio(
        "Sections", TAB_LABELS, key="section", on_change=_go_audit, label_visibility="collapsed"
    )

    # "+ New Chat" → the Operator Console, rendered as an in-app page. Imported
    # lazily so the dependency-light audit deploy still loads (and degrades to a
    # clear message) when the operator's detection/crypto stack isn't installed.
    if st.session_state["view"] == "operator":
        try:
            from observability.operator_app import render as render_operator
        except Exception as exc:  # missing heavy deps in a light deploy, etc.
            st.error(
                "The Operator Console isn't available in this deployment — it needs "
                f"the full detection/crypto/pipeline stack. ({type(exc).__name__}: {exc})"
            )
            return
        render_operator(embedded=True)
        return

    render_hero(
        st,
        headline="Secure Context Pipeline",
        subtitle=SECTION_SUBTITLES[section],
    )

    manifest = read_manifest(_manifest_path())
    events = read_events(os.getenv("AUDIT_LOG_PATH", "audit.jsonl"))
    if manifest is None:
        st.warning(NO_MANIFEST_MSG)

    if section == TAB_LABELS[0]:  # Architecture
        st.markdown(ARCHITECTURE_MD)
        st.code(ARCHITECTURE_DIAGRAM, language="text")

    elif section == TAB_LABELS[1]:  # Source
        if manifest is None:
            st.info("Run the demo to populate the source document.")
        else:
            col1, col2, col3 = st.columns(3)
            col1.metric("file", manifest.source.filename)
            col2.metric("type", manifest.source.kind)
            col3.metric("words", manifest.source.words)

    elif section == TAB_LABELS[2]:  # Flow
        if manifest is None:
            st.info("Run the demo to populate the flow.")
        else:
            st.dataframe(flow_rows(manifest.flow), use_container_width=True)

    elif section == TAB_LABELS[3]:  # Audit (View A)
        st.markdown(
            "**What you're looking at:** a chronological, append-only record of every "
            "transformation in the run — the compliance reviewer's evidence. Each row "
            "carries **token ids + entity types + direction only**; there is **no "
            "raw-value column anywhere**."
        )
        st.markdown(
            "**Lifecycle** (top→bottom): `ENTITY_DETECTED` → `ENTITY_OBFUSCATED` → "
            "`TOKEN_INJECTED_TO_LLM_CONTEXT` (OUTBOUND) → `TOKEN_RESTORED` (INBOUND) → "
            "`VAULT_DESTROYED`. Empty *token*/*direction* cells are expected: detection "
            "records only a type, pseudonyms have no token id, and only the two "
            "cross-boundary events carry a direction."
        )
        if events:
            counts = event_counts(events)
            columns = st.columns(len(counts) or 1)
            for column, (name, count) in zip(columns, counts.items(), strict=False):
                column.metric(name, count)
            # Show ~20 rows tall; remaining events scroll (none are hidden).
            st.dataframe(
                audit_display_rows(events),
                use_container_width=True,
                height=_AUDIT_TABLE_HEIGHT,
            )
            st.success(
                "**How we know it's correct:** the `AuditEvent` type has *no field* for a "
                "raw value, so the log is **structurally incapable** of holding one — and "
                "the lifecycle above shows each detected entity was obfuscated *before* the "
                "OUTBOUND injection and restored only on the INBOUND return, with the vault "
                "destroyed at the end."
            )
        else:
            st.info("No audit events found.")

    elif section == TAB_LABELS[4]:  # Redacted doc
        if manifest is None:
            st.info("Run the demo to populate the redacted document.")
        else:
            st.caption("Exact text sent to the LLM — 0-PII; detected entities highlighted.")
            render_entity_legend(st)
            body = segments_to_html(highlighted_segments(manifest.redacted_document, manifest.tags))
            st.markdown(
                f"<div style='font-family:monospace;white-space:pre-wrap'>{body}</div>",
                unsafe_allow_html=True,
            )

    elif section == TAB_LABELS[5]:  # Round-trip
        if manifest is None:
            st.info("Run the demo to populate the round-trip verdict.")
        else:
            col1, col2, col3 = st.columns(3)
            col1.metric("file", manifest.source.filename)
            col2.metric("type", manifest.source.kind)
            col3.metric("words", manifest.source.words)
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

            timed = [s for s in manifest.flow if s.duration_ms is not None]
            if timed:
                st.markdown("**Time per stage** (this run):")
                rows = [{"stage": s.name, "ms": round(s.duration_ms, 1)} for s in timed]
                total = sum(s.duration_ms for s in timed)
                rows.append({"stage": "total (excl. store + audit)", "ms": round(total, 1)})
                st.dataframe(rows, use_container_width=True)
                st.caption(
                    "Benchmarks (PRD performance targets): obfuscation <2s, full round-trip <15s. "
                    "The LLM call dominates with a live model and is ~0 with the offline mock."
                )

            st.caption(
                "The raw original↔restored side-by-side is shown only in the in-process "
                "View B (CLI) — never persisted here."
            )


if __name__ == "__main__":
    main()
