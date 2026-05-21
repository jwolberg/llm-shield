"""P6-T2: 0-PII run manifest — structure, fail-closed guard, JSON round-trip."""
import pytest

from observability.run_manifest import (
    FlowStep,
    ManifestLeakError,
    RoundTrip,
    SourceDoc,
    build_manifest,
    read_manifest,
    write_manifest,
)

SOURCE = SourceDoc(filename="record.pdf", kind=".pdf", chars=400, words=60)
# A realistic obfuscated doc: a pseudonym (Maria Lopez) + tokens.
REDACTED_DOC = "Client Maria Lopez, SSN [PII_SSN_a1b2], diagnosed with [PHI_DIAGNOSIS_c3]."
PAYLOAD = f"Context:\n{REDACTED_DOC}\n\nQuestion: what is on file for Maria Lopez?"
SURROGATES = [
    ("NAME", "PII", "Maria Lopez"),
    ("SSN", "PII", "[PII_SSN_a1b2]"),
    ("DIAGNOSIS", "PHI", "[PHI_DIAGNOSIS_c3]"),
]
ROUND_TRIP = RoundTrip(matches=True, entity_count=3, mismatch_count=0)
FLOW = [FlowStep("detect", "3 entities", True), FlowStep("guard", "0 PII", True)]


def _build(**overrides):
    kwargs = dict(
        session_id="s1",
        source=SOURCE,
        redacted_document=REDACTED_DOC,
        outbound_payload=PAYLOAD,
        surrogates=SURROGATES,
        round_trip=ROUND_TRIP,
        flow=FLOW,
        forbidden_raw_values=["John Smith", "574-22-1234", "diabetes"],
    )
    kwargs.update(overrides)
    return build_manifest(**kwargs)


def test_build_produces_located_sorted_tags() -> None:
    manifest = _build()
    assert [t.entity_type for t in manifest.tags] == ["NAME", "SSN", "DIAGNOSIS"]  # by position
    assert all(REDACTED_DOC[t.start : t.end] for t in manifest.tags)
    # token id kept for token surrogates; None for the pseudonym
    by_type = {t.entity_type: t.token for t in manifest.tags}
    assert by_type["SSN"] == "[PII_SSN_a1b2]" and by_type["NAME"] is None


def test_build_is_fail_closed_on_raw_value() -> None:
    with pytest.raises(ManifestLeakError) as exc:
        _build(redacted_document=REDACTED_DOC + " 574-22-1234")
    assert "574-22-1234" in exc.value.leaked


def test_round_trip_verdict_preserved() -> None:
    manifest = _build(round_trip=RoundTrip(matches=False, entity_count=5, mismatch_count=2))
    assert manifest.round_trip.matches is False and manifest.round_trip.mismatch_count == 2


def test_write_read_json_roundtrip(tmp_path) -> None:
    path = tmp_path / "run_manifest.json"
    write_manifest(_build(), path)
    loaded = read_manifest(path)
    assert loaded is not None
    assert loaded.redacted_document == REDACTED_DOC
    assert loaded.source.filename == "record.pdf"
    assert len(loaded.tags) == 3 and loaded.round_trip.matches is True


def test_serialized_manifest_has_no_raw_values(tmp_path) -> None:
    path = tmp_path / "run_manifest.json"
    write_manifest(_build(), path)
    blob = path.read_text()
    for raw in ("John Smith", "574-22-1234", "diabetes"):
        assert raw not in blob


def test_read_missing_returns_none(tmp_path) -> None:
    assert read_manifest(tmp_path / "absent.json") is None
