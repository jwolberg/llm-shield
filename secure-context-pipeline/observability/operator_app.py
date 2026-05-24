"""Privileged operator console (P7-T2) — upload, store, choose, obfuscate.

This is **NOT** the shareable View A audit console. It is an in-boundary,
**privileged** surface: it ingests raw documents, encrypts + stores them
(challenge R1 — AES-256 at rest, per-user key, mock KMS), and runs the full
pipeline — so it MAY display raw values (View B). Keep it deployed separately
from the read-only audit console (PRD §7.9). Documents live in memory for the
running session only.

Run it:  ``streamlit run secure-context-pipeline/observability/operator_app.py``
"""
from __future__ import annotations

import asyncio
import sys
import tempfile
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402

from audit.audit_log import AuditLog  # noqa: E402
from core.models import TOKEN_RE, EntitySpan, appears_as_token, overlaps_any  # noqa: E402
from detection.detector import PresidioDetector  # noqa: E402
from obfuscation.config import VISIBLE_ENTITY_TYPES  # noqa: E402
from obfuscation.engine.engine import ObfuscationEngine  # noqa: E402
from observability.console import (  # noqa: E402
    audit_display_rows,
    highlighted_segments,
    segments_to_html,
)
from observability.inspector import payload_pii_leaks  # noqa: E402
from observability.run_manifest import EntityTag, read_manifest  # noqa: E402
from observability.theme import inject_styles, render_entity_legend, render_header  # noqa: E402
from pipeline.llm_client import MockLLMClient, build_llm_client  # noqa: E402
from pipeline.pipeline import SecurePipeline  # noqa: E402
from pipeline.presend_check import PreSendCheckError, PreSendDetectionError  # noqa: E402
from pipeline.session import SessionManager  # noqa: E402
from settings import AppSettings  # noqa: E402
from store.store import SecureDocumentStore  # noqa: E402
from vault.vault import SessionVault  # noqa: E402

USER_ID = "operator"

# Domain-appropriate canned questions per persona (USERS.md). Keeps the demo
# realistic and shows the model reasoning over obfuscated context; free-text
# stays available via the "Other" option.
PERSONA_QUESTIONS: dict[str, list[str]] = {
    "Physician (PHI)": [
        "What is the patient's current diagnosis and medications?",
        "How old is the patient, and what's their MRN?",
        "Summarize this patient's history in 2-3 sentences.",
    ],
    "Attorney (legal)": [
        "Who is the client and what is the case number?",
        "Summarize the settlement terms on record.",
        "What's the current status of this matter?",
    ],
    "Financial advisor (FIN)": [
        "Who is the account holder and what's the account number?",
        "Summarize this client's account activity.",
        "Any large or unusual transactions to review?",
    ],
}
_OTHER_QUESTION = "Other (type your own)…"


@st.cache_resource
def _detector() -> PresidioDetector:
    return PresidioDetector()


def _state():
    if "store" not in st.session_state:
        sessions = SessionManager()
        st.session_state.store = SecureDocumentStore()
        st.session_state.sessions = sessions
        st.session_state.session = asyncio.run(sessions.login(USER_ID))
        st.session_state.audit = AuditLog()
        st.session_state.seen_uploads = set()
        st.session_state.result = None
    if "manifest_path" not in st.session_state:
        # Per-session 0-PII run manifest — powers the round-trip verdict + per-stage
        # timing below. A unique temp file so concurrent operator sessions don't collide.
        st.session_state.manifest_path = str(
            Path(tempfile.gettempdir()) / f"ragshield_operator_manifest_{uuid.uuid4().hex}.json"
        )
    return st.session_state


def _tags(spans: list[EntitySpan]) -> list[EntityTag]:
    return [EntityTag(s.entity_type, s.category.value, None, s.start, s.end) for s in spans]


def _demo_llm():
    llm = build_llm_client(AppSettings.from_env())
    if isinstance(llm, MockLLMClient):  # offline fallback: echo a token so restore is visible
        return MockLLMClient(
            lambda _s, user: "Based on the record, the relevant entry is "
            f"{next((m.group(0) for m in TOKEN_RE.finditer(user)), 'on file')}."
        )
    return llm


async def _surviving_values(original: str, query: str, detector) -> list[tuple[str, str]]:
    """Privileged diagnostic for a pre-send block: which detected identifier
    values survive obfuscation. Reproduces obfuscation with a fresh vault and
    detects PER SEGMENT (matching the gate), excluding visible clinical facts
    (which are kept by policy), so it reports only genuine leak causes.
    """
    engine = ObfuscationEngine(detector, SessionVault())
    survivors: set[tuple[str, str]] = set()
    for source in (original, query):
        obf = await engine.obfuscate(source)
        spans = detector.detect(source)
        visible = [s for s in spans if s.entity_type in VISIBLE_ENTITY_TYPES]
        for s in spans:
            if (
                s.entity_type not in VISIBLE_ENTITY_TYPES
                and not overlaps_any(s.start, s.end, visible)
                and appears_as_token(s.value, obf.text)
            ):
                survivors.add((s.entity_type, s.value))
    return sorted(survivors)


def main() -> None:
    st.set_page_config(page_title="RAG-Shield — Operator Console", layout="wide")
    inject_styles(st)
    render_header(
        st,
        subtitle="Operator Console · upload → obfuscate → call LLM → restore",
        badge="Privileged",
        privileged=True,
    )
    st.error(
        "PRIVILEGED / in-boundary surface. Ingests raw documents and may display raw "
        "values — this is NOT the shareable audit console. Documents are encrypted at "
        "rest (AES-256, per-user key) and kept in memory for this session only."
    )

    state = _state()
    detector = _detector()

    uploaded = st.file_uploader("Upload a document", type=["pdf", "docx", "txt"])
    if uploaded is not None:
        key = f"{uploaded.name}:{uploaded.size}"
        if key not in state.seen_uploads:
            asyncio.run(state.store.put(USER_ID, uploaded.name, uploaded.getvalue()))
            state.seen_uploads.add(key)
            st.success(f"Stored (encrypted at rest): {uploaded.name}")

    docs = asyncio.run(state.store.list_documents(USER_ID))
    if not docs:
        st.info("Upload a document to begin.")
        return

    labels = {doc.doc_id: doc.filename for doc in docs}
    doc_id = st.selectbox("Choose a stored document", list(labels), format_func=lambda d: labels[d])
    persona = st.selectbox("Persona", list(PERSONA_QUESTIONS))
    chosen = st.selectbox("Question", PERSONA_QUESTIONS[persona] + [_OTHER_QUESTION])
    query = (
        st.text_input("Your question", value="What is on file for this client?")
        if chosen == _OTHER_QUESTION
        else chosen
    )

    llm = _demo_llm()
    llm_label = (
        "offline mock (no OPENAI_API_KEY set)"
        if isinstance(llm, MockLLMClient)
        else f"{AppSettings.from_env().llm_model} (live)"
    )
    st.caption(f"LLM target: {llm_label}")

    if st.button("Obfuscate → call LLM → restore"):
        pipeline = SecurePipeline(
            store=state.store,
            sessions=state.sessions,
            detector=detector,
            llm=llm,
            audit=state.audit,
            manifest_path=state.manifest_path,
        )
        original = asyncio.run(state.store.get(USER_ID, doc_id))
        try:
            answer = asyncio.run(
                pipeline.ask(state.session, doc_id, query, source_filename=labels[doc_id])
            )
            state.result = (labels[doc_id], original, answer, read_manifest(state.manifest_path))
        except PreSendCheckError as exc:
            # Fail-closed: a raw value was still in the outbound payload, so nothing
            # was sent to the LLM. Surface which guard fired + a privileged diagnostic.
            state.result = None
            if isinstance(exc, PreSendDetectionError):
                why = (
                    "the **re-detection backstop** — the detector still found these "
                    f"entity type(s) surviving in the payload: **{', '.join(exc.leaked_types)}**"
                )
            else:
                why = (
                    "the **vault guard** — a value the vault obfuscated still appears in "
                    f"the payload (token id(s): {exc.leaked_tokens})"
                )
            st.error(
                f"🛑 Blocked by {why}, so **nothing was sent to the LLM**. "
                "This usually means the detector missed an occurrence of an entity."
            )
            survivors = asyncio.run(_surviving_values(original, query, detector))
            if survivors:
                st.caption(
                    "**Privileged diagnostic** — detected values that survived obfuscation "
                    "(in-boundary view; not logged or sent anywhere):"
                )
                st.table([{"entity type": t, "surviving value": v} for t, v in survivors])
            else:
                st.caption(
                    "No exact survivor reproduced — the block likely came from overlapping "
                    "or partial detection. Check the highlighted original below."
                )
        except Exception as exc:  # surface provider/model errors instead of crashing
            state.result = None
            st.error(
                f"⚠️ LLM call failed — {type(exc).__name__}: {exc}. "
                "Check OPENAI_API_KEY and LLM_MODEL, or unset the key to use the offline mock."
            )

    if state.result is not None:
        filename, original, answer, manifest = state.result
        spans = detector.detect(original)

        st.subheader(f"Round-trip — {filename}")

        st.caption("**1. Original document** — detected entities highlighted (privileged view):")
        render_entity_legend(st)
        # Mirror the engine's overlap carve-out so the highlight matches what is
        # actually obfuscated: a visible region wins, dropping an overlapping
        # non-visible mis-detection (e.g. "Hemoglobin 11.1" read as a NAME).
        visible_spans = [s for s in spans if s.entity_type in VISIBLE_ENTITY_TYPES]
        shown = [
            s
            for s in spans
            if s.entity_type in VISIBLE_ENTITY_TYPES
            or not any(s.start < v.end and v.start < s.end for v in visible_spans)
        ]
        body = segments_to_html(highlighted_segments(original, _tags(shown)), VISIBLE_ENTITY_TYPES)
        st.markdown(
            f"<div style='font-family:monospace;white-space:pre-wrap'>{body}</div>",
            unsafe_allow_html=True,
        )

        st.caption("**2. Obfuscated payload sent to the LLM** — provably 0-PII:")
        st.code(answer.obfuscated_prompt)
        leaks = payload_pii_leaks(answer.obfuscated_prompt, spans)
        if leaks:
            st.error(f"✗ identifier(s) present in payload: {leaks}")
        else:
            st.success("✓ 0 identifier PII in payload (clinical facts visible by policy)")

        st.caption("**3. LLM response** — what the model returned, still tokenized:")
        st.code(answer.obfuscated_answer)

        st.caption("**4. Restored answer** — de-obfuscated, what the user sees:")
        st.info(answer.restored_answer)

        # Round-trip verdict + per-stage timing — the same data the shareable View A
        # console shows on its "6 · Round-trip" tab, read from this run's 0-PII manifest.
        if manifest is not None:
            verdict = manifest.round_trip
            if verdict.matches:
                st.success(
                    f"✓ restored output matches the original — {verdict.entity_count} "
                    f"entities, {verdict.mismatch_count} mismatches"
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
                    "Benchmarks (docs/challenge.md): obfuscation <2s, full round-trip <15s. "
                    "The LLM call dominates with a live model and is ~0 with the offline mock."
                )

        st.subheader("Audit (this session)")
        st.dataframe(audit_display_rows(asyncio.run(state.audit.query())), use_container_width=True)


if __name__ == "__main__":
    main()
