"""P4-T1: the five mandated test scenarios (challenge + PRD §15 code-quality).

1. Happy path — full obfuscated round-trip on the fixture.
2. Entity type not found — benign text passes through; unknown type -> default.
3. Vault miss on de-obfuscation — an unknown token fails safe (scrubbed).
4. Expired session — vault purged, access denied.
5. Concurrent session isolation (async) — sessions cannot see each other's vaults.
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from audit.audit_log import AuditLog
from core.models import TOKEN_RE
from deobfuscation.deobfuscator import Deobfuscator
from detection.detector import PresidioDetector
from obfuscation.config import DEFAULT_STRATEGY, strategy_for
from pipeline.llm_client import MockLLMClient
from pipeline.pipeline import SecurePipeline
from pipeline.session import SessionExpiredError, SessionManager
from store.store import SecureDocumentStore
from tests.fixtures import load_sample
from vault.vault import SessionVault


@pytest.fixture(scope="module")
def detector() -> PresidioDetector:
    return PresidioDetector()


class _Clock:
    def __init__(self, now: datetime) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


def _echo_first_token(_system: str, user: str) -> str:
    return next((m.group(0) for m in TOKEN_RE.finditer(user)), "no token")


def _pipeline(detector: PresidioDetector, sessions: SessionManager | None = None) -> SecurePipeline:
    return SecurePipeline(
        store=SecureDocumentStore(),
        sessions=sessions or SessionManager(),
        detector=detector,
        llm=MockLLMClient(_echo_first_token),
        audit=AuditLog(),
    )


# 1. HAPPY PATH ------------------------------------------------------------
async def test_scenario_1_happy_path(detector: PresidioDetector) -> None:
    sample = load_sample()
    pipeline = _pipeline(detector)
    doc_id = await pipeline.upload("alice", "record.txt", sample.document.encode())
    session = await pipeline.login("alice")
    answer = await pipeline.ask(session, doc_id, sample.query)

    assert [v for v in sample.known_identifiers if v in answer.obfuscated_prompt] == []
    assert TOKEN_RE.search(answer.restored_answer) is None
    assert any(v in answer.restored_answer for v in sample.known_raw_values)


# 2. ENTITY TYPE NOT FOUND -------------------------------------------------
async def test_scenario_2_benign_text_passes_through(detector: PresidioDetector) -> None:
    pipeline = _pipeline(detector)
    doc_id = await pipeline.upload(
        "alice", "memo.txt", b"The quarterly figures improved over the previous period."
    )
    session = await pipeline.login("alice")
    answer = await pipeline.ask(session, doc_id, "Did the figures improve?")
    assert TOKEN_RE.search(answer.obfuscated_prompt) is None  # nothing tokenized
    assert "quarterly figures" in answer.obfuscated_prompt  # benign text untouched


def test_scenario_2_unknown_entity_type_uses_default_strategy() -> None:
    # An entity type with no explicit mapping falls back safely (no KeyError).
    assert strategy_for("SOME_UNMAPPED_TYPE") is DEFAULT_STRATEGY


# 3. VAULT MISS ON DE-OBFUSCATION -----------------------------------------
async def test_scenario_3_vault_miss_on_deobfuscation() -> None:
    vault = SessionVault()  # empty: nothing was ever obfuscated here
    restored = await Deobfuscator().restore("See [PII_NAME_deadbeef] for details.", vault)
    assert "[PII_NAME_deadbeef]" not in restored
    assert TOKEN_RE.search(restored) is None  # unknown token scrubbed, fail-safe


# 4. EXPIRED SESSION -------------------------------------------------------
async def test_scenario_4_expired_session_denied_and_purged() -> None:
    clock = _Clock(datetime(2026, 1, 1, tzinfo=timezone.utc))
    sessions = SessionManager(ttl_seconds=60, clock=clock)
    session = await sessions.login("alice")
    vault = await sessions.vault_for(session.session_id)
    token = await vault.obfuscate("secret", lambda: "[T_0]")

    clock.now += timedelta(seconds=61)
    with pytest.raises(SessionExpiredError):
        await sessions.vault_for(session.session_id)
    assert await vault.restore(token) is None  # purged on expiry


# 5. CONCURRENT SESSION ISOLATION (ASYNC) ----------------------------------
async def test_scenario_5_concurrent_session_isolation(detector: PresidioDetector) -> None:
    sessions = SessionManager()
    pipeline = _pipeline(detector, sessions)
    doc = b"Client Sarah Connor, SSN 612-55-9087, diagnosed with hypertension."

    async def run(user: str):
        doc_id = await pipeline.upload(user, "rec.txt", doc)
        session = await pipeline.login(user)
        await pipeline.ask(session, doc_id, "What is on file?")
        return session

    session_a, session_b = await asyncio.gather(run("alice"), run("bob"))
    assert session_a.session_id != session_b.session_id

    vault_a = await sessions.vault_for(session_a.session_id)
    vault_b = await sessions.vault_for(session_b.session_id)
    # Every surrogate minted in A's vault is unreachable from B's vault.
    for surrogate in await vault_a.known_surrogates():
        assert await vault_b.restore(surrogate) is None
