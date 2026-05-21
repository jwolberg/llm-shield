"""P5-T3 support: JSONL audit sink — persistence, query, no raw values on disk."""
from audit import events as audit_events
from audit.jsonl_sink import JsonlAuditLog, read_events
from core.models import Direction, EventType
from core.protocols import AuditSinkProtocol


def test_implements_protocol(tmp_path) -> None:
    assert isinstance(JsonlAuditLog(tmp_path / "a.jsonl"), AuditSinkProtocol)


async def test_log_and_read_roundtrip(tmp_path) -> None:
    path = tmp_path / "audit.jsonl"
    sink = JsonlAuditLog(path)
    await sink.log(audit_events.entity_obfuscated("s1", "SSN", "[PII_SSN_a1]"))
    await sink.log(audit_events.token_injected_to_llm("s1", "[PII_SSN_a1]"))
    events = read_events(path)
    assert len(events) == 2
    assert events[0].event is EventType.ENTITY_OBFUSCATED
    assert events[0].entity_type == "SSN" and events[0].token == "[PII_SSN_a1]"
    assert events[1].direction is Direction.OUTBOUND


async def test_query_filters_by_session(tmp_path) -> None:
    sink = JsonlAuditLog(tmp_path / "a.jsonl")
    await sink.log(audit_events.entity_detected("s1", "SSN"))
    await sink.log(audit_events.entity_detected("s2", "SSN"))
    assert len(await sink.query(session_id="s1")) == 1


async def test_no_raw_values_persisted(tmp_path) -> None:
    path = tmp_path / "a.jsonl"
    sink = JsonlAuditLog(path)
    await sink.log(audit_events.entity_obfuscated("s1", "SSN", "[PII_SSN_a1]"))
    assert "574-22-1234" not in path.read_text()  # only token ids + types on disk


def test_read_missing_file_returns_empty(tmp_path) -> None:
    assert read_events(tmp_path / "absent.jsonl") == []
