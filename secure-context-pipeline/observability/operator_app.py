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
from tests.fixtures import sample_pdf_path  # noqa: E402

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
from observability.run_manifest import EntityTag, read_manifest  # noqa: E402
from observability.theme import (  # noqa: E402
    inject_styles,
    render_entity_legend,
    render_header,
    render_hero,
)
from pipeline.llm_client import MockLLMClient, build_llm_client  # noqa: E402
from pipeline.pipeline import SecurePipeline  # noqa: E402
from pipeline.presend_check import PreSendCheckError, PreSendDetectionError  # noqa: E402
from pipeline.session import SessionManager  # noqa: E402
from settings import AppSettings  # noqa: E402
from store.store import SecureDocumentStore  # noqa: E402
from vault.vault import SessionVault  # noqa: E402

USER_ID = "operator"

# Domain-appropriate canned questions per persona (USERS.md). The first entry is
# preloaded into the question box when the persona is selected; the rest surface
# as suggestion chips. Free-text stays available — the box is always editable.
PERSONA_QUESTIONS: dict[str, list[str]] = {
    "Physician Q&A": [
        "What is the patient's current diagnosis and medications?",
        "How old is the patient, and what's their MRN?",
        "Summarize this patient's history in 2-3 sentences.",
    ],
    "Legal Q&A": [
        "Who is the client and what is the case number?",
        "Summarize the settlement terms on record.",
        "What's the current status of this matter?",
    ],
    "FA Q&A": [
        "Who is the account holder and what's the account number?",
        "Summarize this client's account activity.",
        "Any large or unusual transactions to review?",
    ],
}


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
        # Preload the sample clinic/legal record so File Search has something to
        # query out of the box (the store is in-memory + per-session). Uploads add more.
        asyncio.run(
            st.session_state.store.put(
                USER_ID, "clinic_legal_record.pdf", sample_pdf_path().read_bytes()
            )
        )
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


def render(*, embedded: bool = False) -> None:
    """Render the Operator Console body.

    ``embedded=True`` is used when the console is shown as a page inside the audit
    app (reached via the sidebar "+ New Chat"): it drops the brand masthead — the
    host sidebar already carries the brand — and uses the centered hero instead.
    The caller is responsible for ``set_page_config`` + ``inject_styles``.
    """
    state = _state()
    detector = _detector()

    llm = _demo_llm()
    llm_label = (
        "Offline mock" if isinstance(llm, MockLLMClient) else AppSettings.from_env().llm_model
    )

    header = render_hero if embedded else render_header
    header(
        st,
        headline="Operator Console",
        subtitle=(
            "Ask anything about your stored documents — obfuscated before it ever "
            "leaves the boundary, then restored just for you."
        ),
        badge=llm_label,
        badge_kind="neutral",
        glyph=True,
        compact=True,
    )

    docs = asyncio.run(state.store.list_documents(USER_ID))
    by_name = {doc.filename: doc.doc_id for doc in docs}

    default_persona = next(iter(PERSONA_QUESTIONS))
    st.session_state.setdefault("op_persona", default_persona)
    st.session_state.setdefault("op_query", "")

    def _clear_query() -> None:
        # Switching persona empties the box so the new persona's placeholder shows.
        st.session_state["op_query"] = ""

    def _set_query(question: str) -> None:
        st.session_state["op_query"] = question

    # The selected persona's first question is the box's placeholder; the rest are chips.
    placeholder_q = PERSONA_QUESTIONS[st.session_state["op_persona"]][0]

    # Composer card: persona · question · File Search · send (mirrors the reference).
    with st.container(border=True, key="composer"):
        persona_col, _ = st.columns([2, 5])
        persona_col.selectbox(
            "Persona",
            list(PERSONA_QUESTIONS),
            key="op_persona",
            on_change=_clear_query,
            label_visibility="collapsed",
        )
        st.text_input(
            "Question",
            key="op_query",
            placeholder=placeholder_q,
            label_visibility="collapsed",
        )
        file_col, _, send_col = st.columns([3, 4, 1])
        chosen_file = file_col.selectbox(
            "File Search",
            list(by_name) or ["(no documents)"],
            key="op_file",
            label_visibility="collapsed",
        )
        send = send_col.button(
            "↑", key="send_btn", use_container_width=True, help="Obfuscate → call the LLM → restore"
        )

    # Collapsed upload bar — the store is in-memory/per-session; uploads add to File Search.
    with st.expander("⬆ Upload new files"):
        st.caption("PDF · DOCX · TXT · max 25MB")
        uploaded = st.file_uploader(
            "Upload a document", type=["pdf", "docx", "txt"], label_visibility="collapsed"
        )
        if uploaded is not None:
            upload_key = f"{uploaded.name}:{uploaded.size}"
            if upload_key not in state.seen_uploads:
                asyncio.run(state.store.put(USER_ID, uploaded.name, uploaded.getvalue()))
                state.seen_uploads.add(upload_key)
                st.success(f"Stored (encrypted at rest): {uploaded.name}")

    # Suggestion chips — the persona's canned questions; click to load one.
    suggestions = PERSONA_QUESTIONS[st.session_state["op_persona"]]
    chip_cols = st.columns(len(suggestions))
    for i, (col, question) in enumerate(zip(chip_cols, suggestions, strict=False)):
        col.button(
            question,
            key=f"chip{i}",
            on_click=_set_query,
            args=(question,),
            use_container_width=True,
        )

    # Fail-loud privileged notice (this surface may display raw values).
    st.error(
        "PRIVILEGED in-boundary surface — ingests raw documents and may display raw values "
        "(not the shareable audit console). Encrypted at rest (AES-256, per-user key); "
        "documents live in memory for this session only."
    )

    # Empty box → use the persona's placeholder question (what the user sees suggested).
    query = st.session_state["op_query"].strip() or placeholder_q
    if send and chosen_file in by_name:
        doc_id = by_name[chosen_file]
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
                pipeline.ask(state.session, doc_id, query, source_filename=chosen_file)
            )
            state.result = (chosen_file, original, answer, read_manifest(state.manifest_path))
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

        st.caption(
            "**2. Obfuscated payload sent to the LLM** — provably 0-PII "
            "(enforced by the fail-closed pre-send guard):"
        )
        st.code(answer.obfuscated_prompt)
        # Reaching here means pipeline.ask() cleared the pre-send guard (vault check +
        # independent re-detection on the actual payload) — the authoritative 0-PII
        # gate. That is stricter than a substring scan, so we report its verdict.
        st.success(
            "✓ 0 identifier PII in payload — the pre-send guard passed before anything "
            "crossed the boundary (clinical facts visible by policy)."
        )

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


def main() -> None:
    """Standalone entry point: run the Operator Console as its own Streamlit app."""
    st.set_page_config(page_title="RAG-Shield — Operator Console", layout="wide")
    inject_styles(st)
    render(embedded=False)


if __name__ == "__main__":
    main()
