"""Session lifecycle (P3-T2).

Each authenticated session owns its own ``SessionVault``. Logging out — or
letting a session expire — **destroys** that vault, so its surrogate<->value
mappings become unrecoverable and a later session can never reach them
(challenge success-criteria, PRD §11). Concurrent sessions are isolated because
each holds a distinct vault.

The clock is injectable so TTL expiry is testable without sleeping.
"""
from __future__ import annotations

import secrets
from collections.abc import Callable
from datetime import datetime, timezone

from core.models import Session
from vault.vault import SessionVault


class SessionError(RuntimeError):
    """Unknown or inaccessible session."""


class SessionExpiredError(SessionError):
    """The session's TTL has elapsed; its vault has been purged."""


class SessionManager:
    def __init__(
        self,
        *,
        ttl_seconds: int = 3600,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self._ttl_seconds = ttl_seconds
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._sessions: dict[str, Session] = {}
        self._vaults: dict[str, SessionVault] = {}

    async def login(self, user_id: str) -> Session:
        session = Session(
            session_id=secrets.token_urlsafe(16),
            user_id=user_id,
            created_at=self._clock(),
        )
        self._sessions[session.session_id] = session
        self._vaults[session.session_id] = SessionVault()
        return session

    def _expired(self, session: Session) -> bool:
        return (self._clock() - session.created_at).total_seconds() > self._ttl_seconds

    async def vault_for(self, session_id: str) -> SessionVault:
        session = self._sessions.get(session_id)
        if session is None:
            raise SessionError("unknown session")
        if self._expired(session):
            await self._purge(session_id)
            raise SessionExpiredError("session expired")
        return self._vaults[session_id]

    async def logout(self, session_id: str) -> None:
        """Destroy the session's vault and forget it. Idempotent."""
        await self._purge(session_id)

    async def _purge(self, session_id: str) -> None:
        vault = self._vaults.pop(session_id, None)
        if vault is not None:
            await vault.destroy()
        self._sessions.pop(session_id, None)
