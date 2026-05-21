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
import sys
from pathlib import Path

# secure-context-pipeline is the source root (not an installed package).
sys.path.insert(0, str(Path(__file__).parent / "secure-context-pipeline"))

from tests.fixtures import load_sample  # noqa: E402

from audit.audit_log import AuditLog  # noqa: E402
from core.models import TOKEN_RE  # noqa: E402
from detection.detector import PresidioDetector  # noqa: E402
from pipeline.llm_client import MockLLMClient, build_llm_client  # noqa: E402
from pipeline.pipeline import SecurePipeline  # noqa: E402
from pipeline.session import SessionManager  # noqa: E402
from settings import AppSettings  # noqa: E402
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

    pipeline = SecurePipeline(
        store=SecureDocumentStore(),
        sessions=SessionManager(ttl_seconds=settings.session_ttl_seconds),
        detector=PresidioDetector(),
        llm=llm,
        audit=(audit := AuditLog()),
    )

    sample = load_sample()
    print(f"LLM backend: {'offline mock' if using_mock else settings.llm_model}")

    _section("1. ORIGINAL DOCUMENT (inside the trust boundary)")
    print(sample.document.strip())

    doc_id = await pipeline.upload(USER_ID, "clinic_legal_record.txt", sample.document.encode())
    session = await pipeline.login(USER_ID)
    print(f"\nUploaded doc_id={doc_id}; logged in session={session.session_id[:8]}…")
    print(f"User query (contains PII): {sample.query!r}")

    answer = await pipeline.ask(session, doc_id, sample.query)

    _section("2. PAYLOAD SENT TO THE LLM (must be 0-PII)")
    print(answer.obfuscated_prompt)
    leaked = [v for v in sample.known_raw_values if v in answer.obfuscated_prompt]
    print(f"\nRaw sensitive values present in outbound payload: {leaked or 'NONE ✓'}")

    _section("3. LLM RESPONSE (tokenized) -> RESTORED FOR USER")
    tokens_left = "LEAK" if TOKEN_RE.search(answer.restored_answer) else "NONE ✓"
    print(f"LLM returned : {answer.obfuscated_answer}")
    print(f"User sees    : {answer.restored_answer}")
    print(f"Leftover tokens shown to user: {tokens_left}")

    _section("4. AUDIT TRAIL (token ids + types only — no raw values)")
    for event in await audit.query(session_id=session.session_id):
        bits = [event.event.value]
        if event.entity_type:
            bits.append(f"type={event.entity_type}")
        if event.token:
            bits.append(f"token={event.token}")
        if event.direction:
            bits.append(f"dir={event.direction.value}")
        print("  " + "  ".join(bits))
    audit_blob = " ".join(str(e) for e in await audit.query())
    leaked_in_audit = [v for v in sample.known_raw_values if v in audit_blob]
    print(f"\nRaw values present in audit log: {leaked_in_audit or 'NONE ✓'}")

    await pipeline.logout(session)
    _section("5. LOGOUT — session vault destroyed")
    print("Vault purged; prior surrogate↔value mappings are now unrecoverable.")


if __name__ == "__main__":
    asyncio.run(main())
