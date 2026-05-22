"""Secure Document Store (P3-T1).

Uploaded documents are text-extracted and encrypted at rest with AES-256-GCM,
using per-user envelope encryption via the mock KMS (a per-document data key
wrapped by the user's master key). A document is retrievable only by its owner
and only with that user's key: a mismatched user fails both the ownership check
and, underneath it, the cryptographic unwrap (challenge R1, PRD §7.1/§11).

Storage is in-memory for the prototype; the encrypt-at-rest + envelope shape is
what a persistent SQLCipher/encrypted-file backend would reuse unchanged.
"""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from core.models import DocumentInfo
from store.extract import extract_text
from store.kms_mock import MockKMS

_NONCE_BYTES = 12


class DocumentAccessError(RuntimeError):
    """Raised when a document is missing or not owned by the requesting user."""


@dataclass(frozen=True, slots=True)
class _StoredDocument:
    owner_id: str
    filename: str
    wrapped_dek: bytes
    ciphertext: bytes  # nonce || AES-256-GCM(text)


class SecureDocumentStore:
    """Implements ``core.protocols.DocumentStoreProtocol``."""

    def __init__(self, kms: MockKMS | None = None) -> None:
        self._kms = kms or MockKMS()
        self._documents: dict[str, _StoredDocument] = {}

    async def put(self, user_id: str, filename: str, data: bytes) -> str:
        text = extract_text(filename, data)
        dek, wrapped_dek = self._kms.generate_data_key(user_id)
        nonce = os.urandom(_NONCE_BYTES)
        ciphertext = nonce + AESGCM(dek).encrypt(nonce, text.encode("utf-8"), None)
        doc_id = secrets.token_urlsafe(12)
        self._documents[doc_id] = _StoredDocument(user_id, filename, wrapped_dek, ciphertext)
        return doc_id

    async def get(self, user_id: str, doc_id: str) -> str:
        document = self._documents.get(doc_id)
        if document is None or document.owner_id != user_id:
            # Same error for "missing" and "not yours" — don't leak existence.
            raise DocumentAccessError("document not found for this user")
        dek = self._kms.unwrap_data_key(user_id, document.wrapped_dek)
        nonce, ciphertext = document.ciphertext[:_NONCE_BYTES], document.ciphertext[_NONCE_BYTES:]
        return AESGCM(dek).decrypt(nonce, ciphertext, None).decode("utf-8")

    async def list_documents(self, user_id: str) -> list[DocumentInfo]:
        """The caller's own documents (id + filename only) — never another user's."""
        return [
            DocumentInfo(doc_id=doc_id, filename=document.filename)
            for doc_id, document in self._documents.items()
            if document.owner_id == user_id
        ]
