"""RAG-Shield end-to-end demo (P3-T5).

Runs the full secure round-trip on the fixture record:
    upload -> login -> ask -> (de-obfuscated answer) -> logout

It shows the three things that matter:
1. The payload sent to the LLM is provably free of raw sensitive values.
2. The user still gets a correct answer with real values restored.
3. The audit trail records every transformation using token ids only.

No API key required: with no OPENAI_API_KEY set it uses an offline mock LLM, so
`python demo.py` works out of the box. Set OPENAI_API_KEY to call a real model.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

# secure-context-pipeline is the source root (not an installed package).
sys.path.insert(0, str(Path(__file__).parent / "secure-context-pipeline"))

from tests.fixtures import load_sample, sample_pdf_path  # noqa: E402

from audit.audit_log import AuditLog  # noqa: E402
from audit.jsonl_sink import JsonlAuditLog  # noqa: E402
from core.models import TOKEN_RE  # noqa: E402
from detection.detector import PresidioDetector  # noqa: E402
from observability.console import render_audit_timeline  # noqa: E402
from observability.inspector import render_transformation  # noqa: E402
from pipeline.llm_client import MockLLMClient, build_llm_client  # noqa: E402
from pipeline.pipeline import SecurePipeline  # noqa: E402
from pipeline.session import SessionManager  # noqa: E402
from settings import AppSettings  # noqa: E402
from store.extract import extract_text  # noqa: E402
from store.store import SecureDocumentStore  # noqa: E402

USER_ID = "demo-user"
RULE = "=" * 72


def _demo_responder(system_prompt: str, user_prompt: str) -> str:
    """Stand-in LLM: answers using only the tokens/surrogates it was given, so
    the de-obfuscation round-trip is visible. Never sees a raw value."""
    question = user_prompt.split("Question:")[-1].strip()
    token = next((m.group(0) for m in TOKEN_RE.finditer(user_prompt)), "the record")
    return (
        f"Regarding your question ({question}) the matching record entry is "
        f"{token}, per the client file."
    )


def _section(title: str) -> None:
    print(f"\n{RULE}\n{title}\n{RULE}")


async def main() -> None:
    settings = AppSettings.from_env()
    llm = build_llm_client(settings)
    using_mock = isinstance(llm, MockLLMClient)
    if using_mock:
        llm = MockLLMClient(_demo_responder)  # richer canned answer for the demo

    # When AUDIT_LOG_PATH is set, persist the audit to JSONL so the Tier-2
    # Streamlit ops console (a separate process) can read the same store; a 0-PII
    # run manifest is written alongside it (RUN_MANIFEST_PATH, else derived).
    audit_path = os.getenv("AUDIT_LOG_PATH")
    if audit_path:
        Path(audit_path).unlink(missing_ok=True)  # fresh store per run
    audit = JsonlAuditLog(audit_path) if audit_path else AuditLog()

    manifest_path = os.getenv("RUN_MANIFEST_PATH")
    if not manifest_path and audit_path:
        manifest_path = str(Path(audit_path).with_name("run_manifest.json"))

    detector = PresidioDetector()
    pipeline = SecurePipeline(
        store=SecureDocumentStore(),
        sessions=SessionManager(ttl_seconds=settings.session_ttl_seconds),
        detector=detector,
        llm=llm,
        audit=audit,
        manifest_path=manifest_path,
    )

    sample = load_sample()
    print(f"LLM backend: {'offline mock' if using_mock else settings.llm_model}")

    # Use the PDF fixture as the source — exercises the store's PDF extraction.
    source_filename = "clinic_legal_record.pdf"
    pdf_bytes = sample_pdf_path().read_bytes()
    processed_text = extract_text(source_filename, pdf_bytes)  # what the pipeline sees

    doc_id = await pipeline.upload(USER_ID, source_filename, pdf_bytes)
    session = await pipeline.login(USER_ID)
    print(f"Uploaded {source_filename} as doc_id={doc_id}; session={session.session_id[:8]}…")
    print(f"User query (contains PII): {sample.query!r}")

    answer = await pipeline.ask(session, doc_id, sample.query, source_filename=source_filename)

    # View B — privileged, in-boundary: the full transformation for this request.
    _section("1. TRANSFORMATION — View B (privileged, in-boundary, never persisted)")
    render_transformation(
        original=processed_text.strip(),
        spans=detector.detect(processed_text),
        obfuscated_payload=answer.obfuscated_prompt,
        obfuscated_response=answer.obfuscated_answer,
        restored=answer.restored_answer,
    )
    leaked = [v for v in sample.known_identifiers if v in answer.obfuscated_prompt]
    tokens_left = "LEAK" if TOKEN_RE.search(answer.restored_answer) else "NONE ✓"
    print(f"\nRaw identifiers in outbound payload: {leaked or 'NONE ✓'}")
    print("(De-identified clinical facts are visible by policy — not a leak.)")
    print(f"Leftover tokens shown to user: {tokens_left}")

    # View A — shareable: what the compliance reviewer can prove from logs alone.
    _section("2. AUDIT TRAIL — View A (compliance reviewer; safe to share)")
    render_audit_timeline(await audit.query(session_id=session.session_id))
    audit_blob = " ".join(str(e) for e in await audit.query())
    leaked_in_audit = [v for v in sample.known_identifiers if v in audit_blob]
    print(f"\nRaw values present in audit log: {leaked_in_audit or 'NONE ✓'}")

    await pipeline.logout(session)
    _section("3. LOGOUT — session vault destroyed")
    print("Vault purged; prior surrogate↔value mappings are now unrecoverable.")


if __name__ == "__main__":
    asyncio.run(main())
