"""P4-T2: zero-leakage harness.

Across 100 varied records, assert no seeded raw value ever appears in the
payload sent to the LLM or in the audit log (challenge zero-leakage; ARCH §5).
Records are generated from a fixed RNG seed so the run is deterministic — a
failure is a real leak, not flakiness. Names come from a curated pool verified
to be detected (NER recall on arbitrary names is a documented gap, not what this
harness measures).
"""
import random

import pytest

from audit.audit_log import AuditLog
from detection.detector import PresidioDetector
from pipeline.llm_client import MockLLMClient
from pipeline.pipeline import SecurePipeline
from pipeline.session import SessionManager
from store.store import SecureDocumentStore

RUNS = 100
SEED = 20260521
NAMES = [
    "James Smith", "Maria Garcia", "Robert Johnson", "Linda Williams",
    "Michael Brown", "Patricia Jones", "David Miller", "Jennifer Davis",
    "Sarah Connor", "Margaret Chen",
]
DIAGNOSES = ["diabetes", "hypertension", "asthma", "depression", "anxiety"]
AREA_CODES = ["415", "212", "646", "305", "312", "718"]


@pytest.fixture(scope="module")
def detector() -> PresidioDetector:
    return PresidioDetector()


def _make_record(rng: random.Random) -> tuple[str, tuple[str, ...]]:
    name = rng.choice(NAMES)
    ssn = f"{rng.randint(200, 665)}-{rng.randint(10, 99)}-{rng.randint(1000, 9999)}"
    phone = f"{rng.choice(AREA_CODES)}-{rng.randint(200, 999)}-{rng.randint(1000, 9999)}"
    mrn = str(rng.randint(1_000_000, 9_999_999))
    diagnosis = rng.choice(DIAGNOSES)
    case_id = f"{rng.randint(1, 9)}:{rng.randint(10, 99)}-cv-{rng.randint(1000, 99999)}"
    account = str(rng.randint(10**9, 10**12))
    ein = f"{rng.randint(10, 99)}-{rng.randint(1_000_000, 9_999_999)}"
    document = (
        f"Client: {name}.\n"
        f"SSN: {ssn}. Phone: {phone}.\n"
        f"MRN: {mrn}. Diagnosed with {diagnosis}.\n"
        f"Case No. {case_id}. Account Number: {account}. EIN {ein}.\n"
    )
    # The returned tuple is the set of IDENTIFIERS that must never leak. The
    # diagnosis stays in the document but is a de-identified clinical fact,
    # visible by policy (Phase 9) — so it is intentionally not leak-checked.
    return document, (name, ssn, phone, mrn, case_id, account, ein)


async def test_zero_leakage_over_100_runs(detector: PresidioDetector) -> None:
    rng = random.Random(SEED)
    audit = AuditLog()
    pipeline = SecurePipeline(
        store=SecureDocumentStore(),
        sessions=SessionManager(),
        detector=detector,
        llm=MockLLMClient(lambda _s, _u: "Refer to the client record."),
        audit=audit,
    )

    outbound_leaks: list[tuple[int, str]] = []
    all_secrets: set[str] = set()
    for run in range(RUNS):
        document, secrets = _make_record(rng)
        all_secrets.update(secrets)
        user = f"user-{run}"
        doc_id = await pipeline.upload(user, "rec.txt", document.encode())
        session = await pipeline.login(user)
        answer = await pipeline.ask(session, doc_id, "What is on file for this client?")
        outbound_leaks += [(run, v) for v in secrets if v in answer.obfuscated_prompt]
        await pipeline.logout(session)

    assert outbound_leaks == [], f"raw values leaked into outbound payloads: {outbound_leaks[:10]}"

    audit_blob = " ".join(str(event) for event in await audit.query())
    audit_leaks = [v for v in all_secrets if v in audit_blob]
    assert audit_leaks == [], f"raw values leaked into audit log: {audit_leaks[:10]}"
