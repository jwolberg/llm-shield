"""P3-T2: session lifecycle — per-session vault, purge on logout/expiry, isolation."""
from datetime import datetime, timedelta, timezone

import pytest

from pipeline.session import SessionError, SessionExpiredError, SessionManager


class _Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


async def test_login_creates_session_with_vault() -> None:
    manager = SessionManager()
    session = await manager.login("alice")
    assert session.user_id == "alice"
    vault = await manager.vault_for(session.session_id)
    assert await vault.obfuscate("x", lambda: "[T_0]") == "[T_0]"


async def test_logout_destroys_vault_mappings() -> None:
    manager = SessionManager()
    session = await manager.login("alice")
    vault = await manager.vault_for(session.session_id)
    token = await vault.obfuscate("secret", lambda: "[T_0]")
    await manager.logout(session.session_id)
    assert await vault.restore(token) is None  # vault destroyed -> unrecoverable


async def test_session_inaccessible_after_logout() -> None:
    manager = SessionManager()
    session = await manager.login("alice")
    await manager.logout(session.session_id)
    with pytest.raises(SessionError):
        await manager.vault_for(session.session_id)


async def test_logout_is_idempotent() -> None:
    manager = SessionManager()
    session = await manager.login("alice")
    await manager.logout(session.session_id)
    await manager.logout(session.session_id)  # no error


async def test_unknown_session_raises() -> None:
    with pytest.raises(SessionError):
        await SessionManager().vault_for("does-not-exist")


async def test_expired_session_is_purged_and_denied() -> None:
    clock = _Clock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    manager = SessionManager(ttl_seconds=60, clock=clock)
    session = await manager.login("alice")
    vault = await manager.vault_for(session.session_id)
    token = await vault.obfuscate("secret", lambda: "[T_0]")

    clock.now += timedelta(seconds=61)  # cross the TTL
    with pytest.raises(SessionExpiredError):
        await manager.vault_for(session.session_id)
    assert await vault.restore(token) is None  # purged on expiry


async def test_concurrent_sessions_are_isolated() -> None:
    manager = SessionManager()
    a = await manager.login("alice")
    b = await manager.login("bob")
    assert a.session_id != b.session_id
    vault_a = await manager.vault_for(a.session_id)
    vault_b = await manager.vault_for(b.session_id)
    token = await vault_a.obfuscate("alice-secret", lambda: "[T_0]")
    assert await vault_b.restore(token) is None  # B cannot see A's mapping
