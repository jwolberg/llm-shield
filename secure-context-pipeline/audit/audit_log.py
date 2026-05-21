"""Append-only audit log (P3-T3).

An in-memory compliance trail implementing ``core.protocols.AuditSinkProtocol``.
Events are only ever appended (no update/delete API), and queries return a copy
so callers can't mutate the record. Every entry is an ``AuditEvent``, which has
no raw-value field — the log is structurally incapable of storing original
values (challenge R7, PRD §7.7).

In-memory suits the prototype; a persistent append-only sink (file/DB) would
implement the same protocol.
"""
from __future__ import annotations

from core.models import AuditEvent, Direction, EventType


class AuditLog:
    def __init__(self) -> None:
        self._events: list[AuditEvent] = []

    async def log(self, event: AuditEvent) -> None:
        self._events.append(event)

    async def query(
        self,
        *,
        session_id: str | None = None,
        event: EventType | None = None,
        direction: Direction | None = None,
    ) -> list[AuditEvent]:
        return [
            entry
            for entry in self._events
            if (session_id is None or entry.session_id == session_id)
            and (event is None or entry.event == event)
            and (direction is None or entry.direction == direction)
        ]
