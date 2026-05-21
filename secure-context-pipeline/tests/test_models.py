"""P0-T2: domain models + protocol contracts."""
from datetime import datetime, timezone

import pytest

from core.models import (
    AuditEvent,
    Category,
    Direction,
    EntitySpan,
    EventType,
    Session,
    Token,
)
from core.protocols import DetectorProtocol, LLMClientProtocol, VaultProtocol


def test_token_render_format() -> None:
    assert str(Token(Category.PHI, "NAME", "a3f2")) == "[PHI_NAME_a3f2]"


def test_token_render_multiword_entity() -> None:
    assert str(Token(Category.FIN, "ACCOUNT_NUMBER", "83aa")) == "[FIN_ACCOUNT_NUMBER_83aa]"


def test_entityspan_valid() -> None:
    span = EntitySpan("NAME", Category.PII, 0, 4, "John", 0.99)
    assert span.value == "John"


@pytest.mark.parametrize(
    ("start", "end", "confidence"),
    [(-1, 2, 0.5), (5, 2, 0.5), (0, 1, 1.5)],
)
def test_entityspan_invalid(start: int, end: int, confidence: float) -> None:
    with pytest.raises(ValueError):
        EntitySpan("NAME", Category.PII, start, end, "x", confidence)


def test_audit_event_carries_no_raw_value() -> None:
    event = AuditEvent.create(
        "sess1",
        EventType.ENTITY_OBFUSCATED,
        entity_type="NAME",
        token="[PII_NAME_x]",
        direction=Direction.OUTBOUND,
    )
    assert not hasattr(event, "value")
    assert not hasattr(event, "original")


def test_session_shape() -> None:
    session = Session("sess1", "user1", datetime.now(timezone.utc))
    assert session.user_id == "user1"


def test_detector_protocol_runtime_checkable() -> None:
    class Dummy:
        def detect(self, text: str) -> list:
            return []

    assert isinstance(Dummy(), DetectorProtocol)


def test_async_protocols_have_methods() -> None:
    class FakeVault:
        async def obfuscate(self, value, mint): ...
        async def restore(self, surrogate): ...
        async def find_leaks(self, text): ...
        async def known_surrogates(self): ...
        async def destroy(self): ...

    class FakeLLM:
        async def complete(self, system_prompt, user_prompt): ...

    assert isinstance(FakeVault(), VaultProtocol)
    assert isinstance(FakeLLM(), LLMClientProtocol)
