"""P3-T1: secure document store — encrypt-at-rest, per-user isolation, extraction."""
import io

import pytest

from core.protocols import DocumentStoreProtocol
from store.extract import UnsupportedDocumentError, extract_text
from store.kms_mock import KmsError, MockKMS
from store.store import DocumentAccessError, SecureDocumentStore


def test_implements_protocol() -> None:
    assert isinstance(SecureDocumentStore(), DocumentStoreProtocol)


async def test_put_get_roundtrip() -> None:
    store = SecureDocumentStore()
    doc_id = await store.put("alice", "notes.txt", b"patient record text")
    assert await store.get("alice", doc_id) == "patient record text"


async def test_encrypted_at_rest() -> None:
    store = SecureDocumentStore()
    await store.put("alice", "notes.txt", b"TopSecretValue")
    stored = b"".join(d.ciphertext for d in store._documents.values())
    assert b"TopSecretValue" not in stored


async def test_list_documents_is_per_user_with_filenames() -> None:
    store = SecureDocumentStore()
    a1 = await store.put("alice", "intake.txt", b"alice one")
    await store.put("alice", "notes.txt", b"alice two")
    await store.put("bob", "secret.txt", b"bob one")

    alice_docs = await store.list_documents("alice")
    assert {d.filename for d in alice_docs} == {"intake.txt", "notes.txt"}
    assert any(d.doc_id == a1 and d.filename == "intake.txt" for d in alice_docs)
    # Isolation: alice never sees bob's documents.
    assert all(d.filename != "secret.txt" for d in alice_docs)
    assert len(await store.list_documents("bob")) == 1
    assert await store.list_documents("carol") == []  # unknown user → empty


async def test_other_user_cannot_retrieve() -> None:
    store = SecureDocumentStore()
    doc_id = await store.put("alice", "notes.txt", b"alice data")
    with pytest.raises(DocumentAccessError):
        await store.get("bob", doc_id)


async def test_unknown_doc_id_raises() -> None:
    store = SecureDocumentStore()
    with pytest.raises(DocumentAccessError):
        await store.get("alice", "nope")


async def test_kms_cross_user_unwrap_fails() -> None:
    # Defense in depth beneath the ownership check: even with the wrapped DEK,
    # another user's key cannot unwrap it.
    kms = MockKMS()
    _, wrapped = kms.generate_data_key("alice")
    with pytest.raises(KmsError):
        kms.unwrap_data_key("bob", wrapped)


def test_extract_txt() -> None:
    assert extract_text("a.txt", b"hello world") == "hello world"


def test_extract_unsupported_raises() -> None:
    with pytest.raises(UnsupportedDocumentError):
        extract_text("image.png", b"\x89PNG")


def test_extract_docx_roundtrip() -> None:
    from docx import Document

    document = Document()
    document.add_paragraph("First line.")
    document.add_paragraph("Second line.")
    buffer = io.BytesIO()
    document.save(buffer)
    text = extract_text("doc.docx", buffer.getvalue())
    assert "First line." in text and "Second line." in text


async def test_docx_upload_roundtrip_through_store() -> None:
    from docx import Document

    document = Document()
    document.add_paragraph("Confidential: SSN 574-22-1234")
    buffer = io.BytesIO()
    document.save(buffer)
    store = SecureDocumentStore()
    doc_id = await store.put("alice", "record.docx", buffer.getvalue())
    assert "574-22-1234" in await store.get("alice", doc_id)


async def test_pdf_fixture_upload_roundtrip_through_store() -> None:
    from tests.fixtures import sample_pdf_path

    store = SecureDocumentStore()
    doc_id = await store.put("alice", "record.pdf", sample_pdf_path().read_bytes())
    extracted = await store.get("alice", doc_id)
    assert "Margaret Chen" in extracted and "574-22-1234" in extracted
