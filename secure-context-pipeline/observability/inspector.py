"""View B — transformation inspector (P5-T2, PRD §7.9).

A privileged, in-process view for building trust during a demo / live review. It
shows a single request's journey: the original document with detected entities
highlighted → the exact obfuscated payload sent to the LLM (with an automated
"0 PII" assertion — "verifiable by inspection") → the tokenized LLM response →
the restored output.

Trust separation (vs. View A, the shareable audit timeline): View B reads **live
in-boundary state**, not the audit log, so it *can* display raw values. It is
therefore clearly labeled privileged, renders to a console only (**never
persisted** to any sink), and is **not a vault backdoor** — it only shows data
the in-boundary process already holds for this request; it never decrypts a vault
or reaches into another session.
"""
from __future__ import annotations

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from core.models import EntitySpan


def payload_pii_leaks(payload: str, spans: list[EntitySpan]) -> list[str]:
    """Detected raw values present in the outbound payload (should be empty)."""
    return sorted({span.value for span in spans if span.value in payload})


def _highlighted_original(original: str, spans: list[EntitySpan]) -> Text:
    text = Text(original)
    for span in spans:
        text.stylize("bold black on yellow", span.start, span.end)
    return text


def render_transformation(
    *,
    original: str,
    spans: list[EntitySpan],
    obfuscated_payload: str,
    obfuscated_response: str,
    restored: str,
    console: Console | None = None,
) -> None:
    console = console or Console()

    console.print(
        Panel(
            "PRIVILEGED — in-boundary inspector. May show raw values; never "
            "persisted; not a vault backdoor.",
            title="View B — transformation inspector",
            style="bold yellow",
        )
    )
    console.print(
        Panel(
            _highlighted_original(original, spans),
            title=f"1. Original document — {len(spans)} entities detected (highlighted)",
        )
    )

    leaks = payload_pii_leaks(obfuscated_payload, spans)
    console.print(Panel(Text(obfuscated_payload), title="2. Exact payload sent to the LLM"))
    if leaks:
        console.print(f"[red]✗ LEAK — raw value(s) in payload: {leaks}[/red]")
    else:
        console.print("[green]✓ 0 PII in payload — no detected raw value present[/green]")

    console.print(Panel(Text(obfuscated_response), title="3. LLM response (tokenized)"))
    console.print(Panel(Text(restored), title="4. Restored output — what the user sees"))
