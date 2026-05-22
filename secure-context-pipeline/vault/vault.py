"""Session-scoped, reversible, encrypted surrogate<->value vault (PRD §7.4).

Properties:
- **Deterministic within a session** (same value -> same surrogate) via a keyed
  fingerprint index; **non-deterministic across sessions** (per-session keys +
  the caller's random minting).
- **Entries encrypted** with a per-session key (Fernet/AES). Surrogate
  generation is delegated to the caller's ``mint`` callback, so the vault is
  decoupled from obfuscation strategies and only owns mapping + consistency +
  collision-checking.
- **Irreversible after ``destroy()``**: the per-session keys are dropped, so
  stored ciphertext can never be decrypted again (challenge "Critical
  Constraint").

The fingerprint key salts a keyed HMAC used only as an internal consistency
index; it is destroyed on teardown and is never the surrogate, so a value is
never recoverable from a surrogate without the vault.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from collections.abc import Callable

from cryptography.fernet import Fernet, InvalidToken

from core.models import appears_as_token

_MAX_MINT_TRIES = 1000


class VaultDestroyedError(RuntimeError):
    """Raised when obfuscating against a vault that has been destroyed."""


class SessionVault:
    """In-memory per-session vault. Implements ``core.protocols.VaultProtocol``."""

    def __init__(self) -> None:
        self._fernet: Fernet | None = Fernet(Fernet.generate_key())
        self._fingerprint_key: bytes | None = secrets.token_bytes(32)
        self._surrogate_by_value: dict[str, str] = {}
        self._ciphertext_by_surrogate: dict[str, bytes] = {}

    def _fingerprint(self, value: str) -> str:
        assert self._fingerprint_key is not None  # guarded by callers
        return hmac.new(
            self._fingerprint_key, value.encode("utf-8"), hashlib.sha256
        ).hexdigest()

    async def obfuscate(self, value: str, mint: Callable[[], str]) -> str:
        if self._fernet is None or self._fingerprint_key is None:
            raise VaultDestroyedError("vault has been destroyed")
        fingerprint = self._fingerprint(value)
        existing = self._surrogate_by_value.get(fingerprint)
        if existing is not None:
            return existing
        surrogate = self._mint_unique(mint)
        self._surrogate_by_value[fingerprint] = surrogate
        self._ciphertext_by_surrogate[surrogate] = self._fernet.encrypt(
            value.encode("utf-8")
        )
        return surrogate

    def _mint_unique(self, mint: Callable[[], str]) -> str:
        for _ in range(_MAX_MINT_TRIES):
            candidate = mint()
            if candidate not in self._ciphertext_by_surrogate:
                return candidate
        raise RuntimeError("could not mint a unique surrogate after retries")

    async def restore(self, surrogate: str) -> str | None:
        if self._fernet is None:
            return None  # destroyed -> fail safe, nothing recoverable
        ciphertext = self._ciphertext_by_surrogate.get(surrogate)
        if ciphertext is None:
            return None
        try:
            return self._fernet.decrypt(ciphertext).decode("utf-8")
        except InvalidToken:
            return None  # corrupted/undecryptable -> fail safe, nothing recoverable

    async def find_leaks(self, text: str) -> list[str]:
        """Surrogates whose decrypted raw value appears verbatim in ``text``.

        Backs the pre-send 0-PII guard (P2-T2): if any value the vault obfuscated
        survives raw in an outbound payload, its surrogate is returned so the
        guard can block. Returns token ids only — never raw values — so callers
        (and any audit of the block) stay leak-safe. Empty after ``destroy()``.
        """
        if self._fernet is None:
            return []
        leaks: list[str] = []
        for surrogate, ciphertext in self._ciphertext_by_surrogate.items():
            try:
                raw = self._fernet.decrypt(ciphertext).decode("utf-8")
            except InvalidToken:
                # Can't verify this entry -> fail closed (block the send) rather
                # than skip it, since this guard gates the trust boundary.
                leaks.append(surrogate)
                continue
            if appears_as_token(raw, text):
                leaks.append(surrogate)
        return leaks

    async def known_surrogates(self) -> list[str]:
        """The obfuscated forms minted this session (tokens + pseudonyms).

        Lets the deobfuscator (P2-T3) find surrogates in an LLM response. These
        are the *replacement* values, not raw values, so exposing them is safe.
        Empty after ``destroy()``.
        """
        return list(self._ciphertext_by_surrogate.keys())

    async def destroy(self) -> None:
        self._fernet = None
        self._fingerprint_key = None
        self._surrogate_by_value.clear()
        self._ciphertext_by_surrogate.clear()
