"""P4-T2: performance benchmarks for the four PRD §10 targets.

- obfuscate a 2,000-word document  < 2s
- vault lookup                      < 5ms / token
- de-obfuscate a 500-token response < 500ms
- full pipeline round-trip          < 15s

Targets are generous; these guard against accidental quadratic blowups rather
than micro-optimising. The LLM is mocked, so the full-pipeline figure excludes
network latency (the <15s budget is for a real call).
"""
from time import perf_counter

import pytest

from audit.audit_log import AuditLog
from deobfuscation.deobfuscator import Deobfuscator
from detection.detector import PresidioDetector
from obfuscation.engine.engine import ObfuscationEngine
from pipeline.llm_client import MockLLMClient
from pipeline.pipeline import SecurePipeline
from pipeline.session import SessionManager
from store.store import SecureDocumentStore
from tests.fixtures import load_sample
from vault.vault import SessionVault


@pytest.fixture(scope="module")
def detector() -> PresidioDetector:
    return PresidioDetector()


def _two_thousand_word_doc() -> str:
    # Representative document: mostly prose with a realistic sprinkling of
    # entities (not a pathological wall of identifiers).
    filler = (
        "The compliance committee reviewed the matter and recorded its "
        "observations for the quarterly file in accordance with firm policy. "
    )  # ~18 words, no entities
    entity = (
        "Client James Smith with SSN 574-22-1234 was seen on 03/14/1979 and "
        "reached at 415-867-5309 regarding Case No. 3:24-cv-01882. "
    )  # ~18 words, 5 entities
    document = (filler * 5 + entity) * 19  # ~2,050 words, ~95 entities
    assert len(document.split()) >= 2000
    return document


async def test_obfuscate_2000_word_doc_under_2s(detector: PresidioDetector) -> None:
    document = _two_thousand_word_doc()
    engine = ObfuscationEngine(detector, SessionVault())
    await engine.obfuscate("warm up")  # exclude one-time spaCy load from the measurement
    start = perf_counter()
    await ObfuscationEngine(detector, SessionVault()).obfuscate(document)
    assert perf_counter() - start < 2.0


async def test_vault_lookup_under_5ms_per_token() -> None:
    vault = SessionVault()
    tokens = [await vault.obfuscate(f"value-{i}", lambda i=i: f"[T_{i:04x}]") for i in range(1000)]
    start = perf_counter()
    for token in tokens:
        await vault.restore(token)
    per_token_ms = (perf_counter() - start) / len(tokens) * 1000
    assert per_token_ms < 5.0


async def test_deobfuscate_500_token_response_under_500ms() -> None:
    vault = SessionVault()
    tokens = [
        await vault.obfuscate(f"secret-value-{i}", lambda i=i: f"[PII_NAME_{i:04x}]")
        for i in range(500)
    ]
    response = "Summary: " + " ".join(f"see {token}" for token in tokens)
    start = perf_counter()
    await Deobfuscator().restore(response, vault)
    assert perf_counter() - start < 0.5


async def test_full_pipeline_round_trip_under_15s(detector: PresidioDetector) -> None:
    sample = load_sample()
    pipeline = SecurePipeline(
        store=SecureDocumentStore(),
        sessions=SessionManager(),
        detector=detector,
        llm=MockLLMClient(lambda _s, _u: "Refer to the client record."),
        audit=AuditLog(),
    )
    doc_id = await pipeline.upload("alice", "record.txt", sample.document.encode())
    session = await pipeline.login("alice")
    start = perf_counter()
    await pipeline.ask(session, doc_id, sample.query)
    assert perf_counter() - start < 15.0
