"""JSONL-backed audit sink (P5-T3 support).

A persistent ``AuditSinkProtocol`` implementation that appends events as JSON
lines, so a separate process (the Tier-2 Streamlit ops console) can read the
**same audit store** the pipeline wrote — something the in-memory ``AuditLog``
cannot do across processes.

It serializes only ``AuditEvent`` fields (timestamp, session id, event type,
entity type, token id, direction) — none of which is a raw value — so the same
"no original values in logs" guarantee holds on disk.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from pathlib import Path

from core.models import AuditEvent, Direction, EventType


def _to_dict(event: AuditEvent) -> dict:
    return {
        "timestamp": event.timestamp.isoformat(),
        "session_id": event.session_id,
        "event": event.event.value,
        "entity_type": event.entity_type,
        "token": event.token,
        "direction": event.direction.value if event.direction else None,
    }


def _from_dict(data: dict) -> AuditEvent:
    return AuditEvent(
        timestamp=datetime.fromisoformat(data["timestamp"]),
        session_id=data["session_id"],
        event=EventType(data["event"]),
        entity_type=data.get("entity_type"),
        token=data.get("token"),
        direction=Direction(data["direction"]) if data.get("direction") else None,
    )


def read_events(path: str | Path) -> list[AuditEvent]:
    """Read all audit events from a JSONL file (empty list if it doesn't exist)."""
    file = Path(path)
    if not file.exists():
        return []
    return [_from_dict(json.loads(line)) for line in file.read_text().splitlines() if line.strip()]


class JsonlAuditLog:
    """Append-only audit sink persisted as JSON lines. Implements AuditSinkProtocol."""

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)

    async def log(self, event: AuditEvent) -> None:
        line = json.dumps(_to_dict(event)) + "\n"
        # Offload the blocking file write so it doesn't stall the event loop.
        await asyncio.to_thread(self._append, line)

    def _append(self, line: str) -> None:
        with self._path.open("a", encoding="utf-8") as handle:
            handle.write(line)

    async def query(
        self,
        *,
        session_id: str | None = None,
        event: EventType | None = None,
        direction: Direction | None = None,
    ) -> list[AuditEvent]:
        return [
            entry
            for entry in read_events(self._path)
            if (session_id is None or entry.session_id == session_id)
            and (event is None or entry.event == event)
            and (direction is None or entry.direction == direction)
        ]
