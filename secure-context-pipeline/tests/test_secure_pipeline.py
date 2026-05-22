"""P3-T5: end-to-end orchestrator — upload->login->ask->logout on the fixture."""
import pytest

from audit.audit_log import AuditLog
from core.models import TOKEN_RE, EventType
from detection.detector import PresidioDetector
from observability.run_manifest import read_manifest
from pipeline.llm_client import MockLLMClient
from pipeline.pipeline import SecurePipeline
from pipeline.session import SessionError, SessionManager
from store.store import SecureDocumentStore
from tests.fixtures import load_sample


@pytest.fixture(scope="module")
def detector() -> PresidioDetector:
    return PresidioDetector()


def _echo_first_token(_system: str, user: str) -> str:
    # The mock LLM only ever sees obfuscated text; echo a token so restoration
    # is observable in the answer.
    token = next((m.group(0) for m in TOKEN_RE.finditer(user)), "the record")
    return f"The relevant entry is {token}."


async def test_end_to_end_roundtrip_no_leak_and_audited(detector: PresidioDetector) -> None:
    store, sessions, audit = SecureDocumentStore(), SessionManager(), AuditLog()
    pipeline = SecurePipeline(
        store=store,
        sessions=sessions,
        detector=detector,
        llm=MockLLMClient(_echo_first_token),
        audit=audit,
    )
    sample = load_sample()

    doc_id = await pipeline.upload("alice", "record.txt", sample.document.encode())
    session = await pipeline.login("alice")
    answer = await pipeline.ask(session, doc_id, sample.query)

    # 1. Outbound payload is free of every identifier (clinical facts are visible
    #    by policy — Phase 9 — so they are not leak-checked here).
    assert [v for v in sample.known_identifiers if v in answer.obfuscated_prompt] == []
    # 2. User sees a restored real value and no leftover tokens.
    assert TOKEN_RE.search(answer.restored_answer) is None
    assert any(v in answer.restored_answer for v in sample.known_raw_values)
    # 3. Audit recorded events, none containing a raw value.
    log = await audit.query(session_id=session.session_id)
    assert log
    blob = " ".join(str(event) for event in log)
    assert [v for v in sample.known_identifiers if v in blob] == []


async def test_logout_purges_vault_and_blocks_further_use(detector: PresidioDetector) -> None:
    store, sessions, audit = SecureDocumentStore(), SessionManager(), AuditLog()
    pipeline = SecurePipeline(
        store=store, sessions=sessions, detector=detector, llm=MockLLMClient(), audit=audit
    )
    doc_id = await pipeline.upload("alice", "record.txt", load_sample().document.encode())
    session = await pipeline.login("alice")
    await pipeline.ask(session, doc_id, "Who is on file?")

    await pipeline.logout(session)
    assert len(await audit.query(event=EventType.VAULT_DESTROYED)) == 1
    with pytest.raises(SessionError):
        await pipeline.ask(session, doc_id, "Who is on file?")  # vault gone


async def test_ask_writes_0pii_manifest_with_round_trip_verdict(
    detector: PresidioDetector, tmp_path
) -> None:
    sample = load_sample()
    manifest_path = tmp_path / "run_manifest.json"
    pipeline = SecurePipeline(
        store=SecureDocumentStore(),
        sessions=SessionManager(),
        detector=detector,
        llm=MockLLMClient(_echo_first_token),
        audit=AuditLog(),
        manifest_path=manifest_path,
    )
    doc_id = await pipeline.upload("alice", "record.txt", sample.document.encode())
    session = await pipeline.login("alice")
    await pipeline.ask(session, doc_id, sample.query, source_filename="record.txt")

    manifest = read_manifest(manifest_path)
    assert manifest is not None
    assert manifest.round_trip.matches is True and manifest.round_trip.mismatch_count == 0
    assert manifest.tags and manifest.source.filename == "record.txt"
    # Per-stage timing recorded (powers the console's Round-trip timing view).
    assert any(s.duration_ms is not None for s in manifest.flow)
    # The persisted manifest contains no identifier (clinical facts are visible).
    blob = manifest_path.read_text()
    assert [v for v in sample.known_identifiers if v in blob] == []
