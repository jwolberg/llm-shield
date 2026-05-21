"""Pre-send 0-PII guard (P2-T2).

The last line of defense before any payload leaves the trust boundary
(ARCH §5 rule 2; challenge R5 / success-criteria). It is **fail-closed**: if any
raw value the vault obfuscated still appears in the outbound text, the call is
blocked rather than sent.

This is a vault-backed integrity check, not a detector re-run — pseudonyms are
realistic synthetic PII and would trip a detector, whereas this verifies the
specific raw values we handled never survive. It therefore does *not* substitute
for detection coverage (a value the detector never found is also unknown to the
vault); it guarantees nothing we obfuscated leaks back out.
"""
from __future__ import annotations

from core.protocols import VaultProtocol


class PreSendCheckError(RuntimeError):
    """Raised when an outbound payload still contains a raw value (blocks send)."""

    def __init__(self, leaked_tokens: list[str]) -> None:
        self.leaked_tokens = leaked_tokens
        # Message references token ids only, never raw values.
        super().__init__(
            f"pre-send guard blocked: raw value(s) present for token(s) {leaked_tokens}"
        )


async def assert_no_raw_values(text: str, vault: VaultProtocol) -> None:
    """Block (raise) if any vault-known raw value is present in ``text``."""
    leaks = await vault.find_leaks(text)
    if leaks:
        raise PreSendCheckError(leaks)
