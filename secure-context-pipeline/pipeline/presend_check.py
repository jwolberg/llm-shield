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

2. ``assert_no_detected_entities`` — an *independent re-detection backstop*
   (added per docs/review-findings.md): re-runs the detector on the outbound
   payload and blocks any detected entity that is not an intentional surrogate.
   This catches a *detected-but-unobfuscated* entity that check (1) cannot see
   (because such a value was never minted into the vault).

**Known limitation (state it in review):** check (2) re-uses the same detector,
so it shares the detector's blind spot — it cannot catch an entity the detector
never recognizes. "Zero PII in transit" is therefore bounded by detector recall;
the true fix is better recall plus an *independent* detection mechanism. These
checks are defense in depth, not a completeness guarantee.
"""
from __future__ import annotations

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


def _covered_by_surrogate(value: str, surrogates: list[str]) -> bool:
    """A detected span is allowed only if it is (part of) an intentional surrogate.

    Bidirectional containment so a partial detection of a multi-word pseudonym
    (e.g. only the first name) and a detection spanning a surrogate are both
    treated as covered.
    """
    return any(s and (value in s or s in value) for s in surrogates)


async def assert_no_detected_entities(
    text: str, detector: DetectorProtocol, known_surrogates: list[str]
) -> None:
    """Independent fail-closed backstop: block if the detector finds an entity in
    the outbound ``text`` that is not an intentional surrogate.

    Pseudonyms are deliberately realistic and re-detect as entities, so they are
    allow-listed via ``known_surrogates``. See the module docstring for the
    detector-recall limitation this does *not* overcome.
    """
    leaked_types = [
        span.entity_type
        for span in detector.detect(text)
        if not _covered_by_surrogate(span.value, known_surrogates)
    ]
    if leaked_types:
        raise PreSendDetectionError(leaked_types)
