"""View A — compliance / audit timeline (P5-T1, PRD §7.9).

The security/compliance reviewer's surface (see docs/USERS.md): a human-readable
timeline of the audit log so they can *prove, from logs alone*, that only token
ids + entity types — never raw values — crossed the boundary.

It reads **only** ``AuditEvent``s (the audit log). Those have no raw-value field
by construction, so this view is structurally incapable of showing an original
value. It never touches a vault and is safe to show anyone.
"""
from __future__ import annotations

import html
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from rich.console import Console
from rich.table import Table

from core.models import AuditEvent
from observability.run_manifest import EntityTag, FlowStep


def event_counts(events: list[AuditEvent]) -> dict[str, int]:
    """Count events by type — the reviewer's at-a-glance summary."""
    return dict(Counter(event.event.value for event in events))


@dataclass(frozen=True, slots=True)
class Segment:
    """A run of the redacted document: ``label``/``token`` set ⇒ a tagged entity."""

    text: str
    label: str | None
    token: str | None


def highlighted_segments(text: str, tags: Sequence[EntityTag]) -> list[Segment]:
    """Split the (obfuscated) document into plain + tagged runs for highlighting."""
    segments: list[Segment] = []
    cursor = 0
    for tag in sorted(tags, key=lambda t: t.start):
        if tag.start < cursor:
            continue  # skip overlap
        if tag.start > cursor:
            segments.append(Segment(text[cursor : tag.start], None, None))
        segments.append(Segment(text[tag.start : tag.end], tag.entity_type, tag.token))
        cursor = tag.end
    if cursor < len(text):
        segments.append(Segment(text[cursor:], None, None))
    return segments


def segments_to_html(
    segments: Sequence[Segment], visible_types: frozenset[str] = frozenset()
) -> str:
    """Render segments to HTML; tagged runs become <mark> with a type/token title.

    Entity types in ``visible_types`` render as *kept* (green) rather than
    *obfuscated* (amber), so a highlight does not imply a kept clinical fact will
    be redacted."""
    parts: list[str] = []
    for segment in segments:
        if segment.label is None:
            parts.append(html.escape(segment.text))
            continue
        kept = segment.label in visible_types
        note = "kept (visible)" if kept else (segment.token or "obfuscated")
        # Theme-aligned (observability/theme.py KEEP_*/OBF_* tokens): green = kept
        # clinical fact, amber = obfuscated identifier. Explicit text color + border
        # keeps WCAG-AA contrast on both swatches and matches the legend chips.
        bg, fg, border = (
            ("#e3ecd9", "#3f5132", "#c4d4ad") if kept else ("#f6e7bf", "#6f5410", "#e6cf94")
        )
        style = (
            f"background:{bg};color:{fg};border:1px solid {border};"
            "border-radius:3px;padding:0 .18em;font-weight:500"
        )
        title = f"{segment.label} · {note}"
        parts.append(
            f'<mark style="{style}" title="{html.escape(title)}">'
            f"{html.escape(segment.text)}</mark>"
        )
    return "".join(parts)


def flow_rows(flow: Sequence[FlowStep]) -> list[dict[str, str]]:
    """Flow steps as display rows for a tabular renderer."""
    return [{"step": s.name, "detail": s.detail, "ok": "✓" if s.ok else "✗"} for s in flow]


def audit_display_rows(events: list[AuditEvent]) -> list[dict[str, str]]:
    """View A rows for a tabular renderer (e.g. the Streamlit console).

    Token ids + entity types + actions only — no raw values (the source
    ``AuditEvent`` has no value field)."""
    return [
        {
            "time": event.timestamp.strftime("%Y-%m-%d %H:%M:%S"),
            "session": event.session_id[:8],
            "event": event.event.value,
            "type": event.entity_type or "",
            "token": event.token or "",
            "direction": event.direction.value if event.direction else "",
        }
        for event in events
    ]


def render_audit_timeline(
    events: list[AuditEvent],
    *,
    console: Console | None = None,
    title: str = "Audit timeline — View A (compliance / reviewer)",
) -> None:
    console = console or Console()

    if not events:
        console.print(f"[bold]{title}[/bold]\n[dim]no audit events recorded[/dim]")
        return

    table = Table(title=title, title_style="bold", header_style="bold cyan")
    table.add_column("Time", style="dim", no_wrap=True)
    table.add_column("Session", no_wrap=True)
    table.add_column("Event")
    table.add_column("Type")
    table.add_column("Token id")
    table.add_column("Dir", no_wrap=True)

    for event in events:
        table.add_row(
            event.timestamp.strftime("%H:%M:%S"),
            event.session_id[:8],
            event.event.value,
            event.entity_type or "—",
            event.token or "—",
            event.direction.value if event.direction else "—",
        )

    console.print(table)
    summary = "  ".join(f"{name}={count}" for name, count in event_counts(events).items())
    console.print(f"[dim]{len(events)} events  ·  {summary}[/dim]")
    console.print(
        "[green]✓ logs contain token ids + entity types only — "
        "no raw values (structural guarantee)[/green]"
    )
