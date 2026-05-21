"""Mock KMS — per-user master keys + envelope encryption (P3-T1).

Stands in for a real KMS/HSM (AWS KMS, Cloud KMS) with the same envelope shape:
each user has a 256-bit master key (KEK) that never leaves the KMS; payloads are
encrypted with a per-payload data key (DEK) that is wrapped by the user's KEK.
Swapping in a real KMS later is a change here only (PRD §7.1 "KMS-compatible").

Cross-user isolation is cryptographic: a DEK wrapped with user A's KEK cannot be
unwrapped with user B's KEK (raises ``KmsError``).
"""
from __future__ import annotations

import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_BYTES = 12


class KmsError(RuntimeError):
    """Raised when a data key cannot be unwrapped (e.g. wrong user key)."""


class MockKMS:
    def __init__(self) -> None:
        self._keks: dict[str, bytes] = {}  # user_id -> 256-bit master key

    def _kek(self, user_id: str) -> bytes:
        key = self._keks.get(user_id)
        if key is None:
            key = AESGCM.generate_key(bit_length=256)
            self._keks[user_id] = key
        return key

    def generate_data_key(self, user_id: str) -> tuple[bytes, bytes]:
        """Return ``(plaintext_dek, wrapped_dek)`` for ``user_id``."""
        dek = AESGCM.generate_key(bit_length=256)
        nonce = os.urandom(_NONCE_BYTES)
        wrapped = nonce + AESGCM(self._kek(user_id)).encrypt(nonce, dek, None)
        return dek, wrapped

    def unwrap_data_key(self, user_id: str, wrapped: bytes) -> bytes:
        nonce, ciphertext = wrapped[:_NONCE_BYTES], wrapped[_NONCE_BYTES:]
        try:
            return AESGCM(self._kek(user_id)).decrypt(nonce, ciphertext, None)
        except InvalidTag as exc:
            raise KmsError("cannot unwrap data key with this user's key") from exc
