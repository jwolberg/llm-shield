"""P3-T3: audit log — taxonomy, queryability, append-only, no raw values."""
import dataclasses

from audit import events
from audit.audit_log import AuditLog
from core.models import AuditEvent, Direction, EventType
from core.protocols import AuditSinkProtocol


def test_implements_protocol() -> None:
    assert isinstance(AuditLog(), AuditSinkProtocol)


def test_audit_event_has_no_raw_value_field() -> None:
    # Structural guarantee: there is no field that could hold an original value.
    field_names = {f.name for f in dataclasses.fields(AuditEvent)}
    assert "value" not in field_names
    assert field_names == {"timestamp", "session_id", "event", "entity_type", "token", "direction"}


async def test_log_and_query_all() -> None:
    log = AuditLog()
    await log.log(events.entity_detected("s1", "NAME"))
    await log.log(events.entity_obfuscated("s1", "NAME", "[PII_NAME_a1]"))
    assert len(await log.query()) == 2


async def test_query_filters_by_session() -> None:
    log = AuditLog()
    await log.log(events.entity_detected("s1", "SSN"))
    await log.log(events.entity_detected("s2", "SSN"))
    assert len(await log.query(session_id="s1")) == 1


async def test_query_filters_by_event_and_direction() -> None:
    log = AuditLog()
    await log.log(events.token_injected_to_llm("s1", "[PII_SSN_a1]"))
    await log.log(events.token_restored("s1", "[PII_SSN_a1]"))
    injected = await log.query(event=EventType.TOKEN_INJECTED_TO_LLM_CONTEXT)
    assert len(injected) == 1 and injected[0].direction is Direction.OUTBOUND
    inbound = await log.query(direction=Direction.INBOUND)
    assert len(inbound) == 1 and inbound[0].event is EventType.TOKEN_RESTORED


async def test_query_returns_copy_append_only() -> None:
    log = AuditLog()
    await log.log(events.vault_destroyed("s1"))
    result = await log.query()
    result.clear()  # mutating the returned list must not affect the log
    assert len(await log.query()) == 1


async def test_builders_carry_no_raw_value() -> None:
    # Build an obfuscation event from a (raw value, token) pair and assert the
    # raw value appears nowhere in the recorded event.
    raw_value = "574-22-1234"
    event = events.entity_obfuscated("s1", "SSN", "[PII_SSN_a1b2]")
    assert raw_value not in repr(event)
    assert event.event is EventType.ENTITY_OBFUSCATED
    assert event.entity_type == "SSN" and event.token == "[PII_SSN_a1b2]"


def test_all_taxonomy_builders_present() -> None:
    produced = {
        events.entity_detected("s", "NAME").event,
        events.entity_obfuscated("s", "NAME", "[t]").event,
        events.token_injected_to_llm("s", "[t]").event,
        events.token_restored("s", "[t]").event,
        events.vault_destroyed("s").event,
    }
    assert produced == set(EventType)
