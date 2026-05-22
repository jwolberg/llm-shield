"""Pre-send 0-PII guard (P2-T2).

The last line of defense before any payload leaves the trust boundary
(ARCH §5 rule 2; challenge R5 / success-criteria). It is **fail-closed**: if any
raw value the vault obfuscated still appears in the outbound text, the call is
blocked rather than sent.

Two complementary checks:

1. ``assert_no_raw_values`` — a *vault-backed integrity check*: verifies the
   specific raw values we obfuscated never survive in the payload. Pseudonyms are
   realistic synthetic PII and would trip a detector, which is why this check is
   vault-backed rather than a detector re-run.

2. ``assert_detected_values_obfuscated`` — an *independent re-detection backstop*
   (added per docs/review-findings.md): re-runs the detector on the **source**
   and blocks if any detected raw value survives verbatim in the outbound
   payload. This catches a *detected-but-unobfuscated* entity that check (1)
   cannot see (because such a value was never minted into the vault), and it is
   deterministic — it never consults the detector's (noisy) detections on the
   transformed output, only whether a *source* value survived.

**Known limitation (state it in review):** check (2) re-uses the same detector,
so it shares the detector's blind spot — it cannot catch an entity the detector
never recognizes. "Zero PII in transit" is therefore bounded by detector recall;
the true fix is better recall plus an *independent* detection mechanism. These
checks are defense in depth, not a completeness guarantee.
"""
from __future__ import annotations

import asyncio

from core.models import appears_as_token, overlaps_any
from core.protocols import DetectorProtocol, VaultProtocol


class PreSendCheckError(RuntimeError):
    """Raised when an outbound payload still contains a raw value (blocks send)."""

    def __init__(self, leaked_tokens: list[str]) -> None:
        self.leaked_tokens = leaked_tokens
        # Message references token ids only, never raw values.
        super().__init__(
            f"pre-send guard blocked: raw value(s) present for token(s) {leaked_tokens}"
        )


class PreSendDetectionError(PreSendCheckError):
    """Raised when the re-detection backstop finds an unprotected entity.

    Subclass of ``PreSendCheckError`` so existing fail-closed handling catches it
    too. Reports entity *types* only — never raw values.
    """

    def __init__(self, leaked_types: list[str]) -> None:
        self.leaked_types = sorted(set(leaked_types))
        RuntimeError.__init__(
            self,
            f"pre-send backstop blocked: unprotected entity type(s) {self.leaked_types}",
        )


async def assert_no_raw_values(text: str, vault: VaultProtocol) -> None:
    """Block (raise) if any vault-known raw value is present in ``text``."""
    leaks = await vault.find_leaks(text)
    if leaks:
        raise PreSendCheckError(leaks)


async def assert_detected_values_obfuscated(
    source: str,
    payload: str,
    detector: DetectorProtocol,
    visible_types: frozenset[str] = frozenset(),
) -> None:
    """Independent fail-closed backstop: re-detect entities on ``source`` and
    block if any detected raw value survives verbatim in ``payload``.

    Computed without consulting the vault, so it catches a detected entity the
    obfuscation step failed to remove — a different failure mode than
    ``assert_no_raw_values``. Deterministic: the detector runs on the fixed
    source, never on the (pseudonym-bearing, noisily re-detected) output. Entity
    types in ``visible_types`` are intentionally kept and not flagged.

    Shares the detector's blind spot: a value the detector never recognizes is
    not caught here either, so "zero PII in transit" remains bounded by recall.
    """
    spans = await asyncio.to_thread(detector.detect, source)  # CPU-bound; off the loop
    # Mirror the engine's overlap carve-out: a non-visible span overlapping a
    # visible region (e.g. "Hemoglobin 11.1" mis-tagged NAME over a LAB_RESULT)
    # is kept visible by the engine, so it is not a leak.
    visible = [s for s in spans if s.entity_type in visible_types]
    leaked_types = sorted(
        {
            span.entity_type
            for span in spans
            if span.entity_type not in visible_types
            and not overlaps_any(span.start, span.end, visible)
            and appears_as_token(span.value, payload)
        }
    )
    if leaked_types:
        raise PreSendDetectionError(leaked_types)
