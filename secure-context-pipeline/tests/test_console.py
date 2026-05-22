"""P5-T1: View A audit timeline — renders events, never shows raw values."""
import io

from rich.console import Console

from audit import events as audit_events
from observability.console import (
    audit_display_rows,
    event_counts,
    flow_rows,
    highlighted_segments,
    render_audit_timeline,
    segments_to_html,
)
from observability.run_manifest import EntityTag, FlowStep


def _events():
    return [
        audit_events.entity_detected("session-abcdef12", "SSN"),
        audit_events.entity_obfuscated("session-abcdef12", "SSN", "[PII_SSN_a1b2]"),
        audit_events.token_injected_to_llm("session-abcdef12", "[PII_SSN_a1b2]"),
        audit_events.token_restored("session-abcdef12", "[PII_SSN_a1b2]"),
        audit_events.vault_destroyed("session-abcdef12"),
    ]


def _render(events) -> str:
    buffer = io.StringIO()
    render_audit_timeline(events, console=Console(file=buffer, width=200))
    return buffer.getvalue()


def test_event_counts() -> None:
    counts = event_counts(_events())
    assert counts["ENTITY_OBFUSCATED"] == 1
    assert counts["TOKEN_INJECTED_TO_LLM_CONTEXT"] == 1
    assert sum(counts.values()) == 5


def test_timeline_shows_types_tokens_and_actions() -> None:
    out = _render(_events())
    assert "ENTITY_DETECTED" in out
    assert "SSN" in out
    assert "PII_SSN_a1b2" in out  # token id is shown
    assert "OUTBOUND" in out and "INBOUND" in out


def test_timeline_never_shows_a_raw_value() -> None:
    # The reviewer's view is built only from AuditEvents, which carry no raw
    # values; even if a caller mistakenly passed one, it has nowhere to live.
    out = _render(_events())
    assert "574-22-1234" not in out  # the SSN behind [PII_SSN_a1b2]


def test_empty_log_renders_gracefully() -> None:
    out = _render([])
    assert "no audit events" in out


def test_audit_display_rows_carry_no_raw_values() -> None:
    rows = audit_display_rows(_events())
    assert rows[1]["event"] == "ENTITY_OBFUSCATED" and rows[1]["token"] == "[PII_SSN_a1b2]"
    assert set(rows[0]) == {"time", "session", "event", "type", "token", "direction"}
    assert all("574-22-1234" not in str(value) for row in rows for value in row.values())


# --- redacted-document highlighting (View B-style, over the obfuscated text) ---

_REDACTED = "Client Maria Lopez, SSN [PII_SSN_a1b2]."


def _tag(entity_type: str, token: str | None, value: str) -> EntityTag:
    start = _REDACTED.index(value)
    return EntityTag(entity_type, "PII", token, start, start + len(value))


_TAGS = [_tag("NAME", None, "Maria Lopez"), _tag("SSN", "[PII_SSN_a1b2]", "[PII_SSN_a1b2]")]


def test_highlighted_segments_split_plain_and_tagged() -> None:
    segments = highlighted_segments(_REDACTED, _TAGS)
    tagged = [(s.text, s.label) for s in segments if s.label]
    assert ("Maria Lopez", "NAME") in tagged
    assert ("[PII_SSN_a1b2]", "SSN") in tagged
    assert "".join(s.text for s in segments) == _REDACTED  # lossless reassembly


def test_segments_to_html_marks_entities_and_escapes() -> None:
    out = segments_to_html(highlighted_segments(_REDACTED, _TAGS))
    assert "<mark" in out and "PII_SSN_a1b2" in out
    assert "574-22-1234" not in out  # only obfuscated text is shown


def test_segments_to_html_distinguishes_visible_types() -> None:
    segs = highlighted_segments(_REDACTED, _TAGS)
    obfuscated = segments_to_html(segs)
    kept = segments_to_html(segs, visible_types=frozenset({"NAME"}))
    assert "kept (visible)" in kept and "kept (visible)" not in obfuscated  # green vs amber


def test_flow_rows_map_steps() -> None:
    rows = flow_rows([FlowStep("guard", "0 PII", True), FlowStep("round-trip", "MISMATCH", False)])
    assert rows[0] == {"step": "guard", "detail": "0 PII", "ok": "✓"}
    assert rows[1]["ok"] == "✗"
