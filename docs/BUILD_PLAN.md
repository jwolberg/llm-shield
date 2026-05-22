# Build Plan

## Project
- **Name:** RAG-Shield — Secure Context Pipeline (deliverable package: `secure-context-pipeline`)
- **Summary:** Middleware that ingests sensitive docs, detects PII/PHI/legal/financial entities, obfuscates them (tokenization + pseudonymization) with a session-scoped reversible vault, calls an external LLM with only obfuscated context, restores the answer for the user, and audits every transformation — raw values never leave the trust boundary. 8–10h take-home; prototype, not production.

## Source of Truth (authority order — higher wins on conflict)
1. **/docs/challenge.md** — authoritative hard requirements, acceptance, benchmarks, rubric.
2. **/docs/PRD.md** — scope, decisions, per-component requirements, milestones.
3. **/docs/ARCHITECTURE.md** — module layout, component interfaces, data-flow contracts, tech stack.
- *Not used:* `/docs/ux.md` (none — no UI). `/docs/readme-draft.md` & `/docs/live-review-prep.md` are deliverable-content trackers, not plan inputs.

## Planning Assumptions
- **Vault backend** (PRD §12 open): in-process **per-session encrypted store** (entries encrypted with a per-session key; nothing persisted) — satisfies `<5ms` lookup, cross-session isolation, and "irreversible across sessions" for free. Document Store uses **SQLCipher or encrypted file store** (persistent, per-user key). *Assumption — revisit if persistence of vault is required.*
- **LLM key** (PRD §12 open): read from `.env` (`OPENAI_API_KEY`); demo degrades to a mockable LLM client if absent so tests/CI never need a live key.
- **Observability console** (PRD §12 open): build **Tier 1 (`rich`)** by default; Tier 2 (Streamlit) only if time remains (Phase 5).
- Provider = **OpenAI**, model **`gpt-5.4-nano`** (model ID in `.env`/config; behind an adapter so it's swappable; Anthropic also acceptable).

## Architecture Notes
- **Stack:** Python 3.10+, `asyncio` everywhere; `cryptography` (AES-256-GCM/Fernet); Presidio (+spaCy); OpenAI async SDK (`gpt-5.4-nano`); SQLCipher/encrypted-file; pytest + pytest-asyncio; Docker. (PRD §15 tech stack, ARCH §2)
- **Module layout (mandated):** `secure-context-pipeline/{store,detection,obfuscation/{strategies,engine},vault,pipeline,deobfuscation,audit,observability,tests}` + `docker-compose.yml` + `README.md`. (challenge Deliverables, ARCH §3)
- **Cross-cutting invariants (ARCH §5 — every ticket must respect):**
  1. Raw values exist only inside the boundary.
  2. Outbound to LLM = obfuscated **context AND query**; pre-send 0-PII guard.
  3. Logs/audit = token IDs + types only, never raw values (hard req).
  4. Restore only inside the boundary, for the authenticated session.
  5. Low-confidence detections **redacted entirely** (fail-safe).
- **Data-flow ordering is load-bearing:** detect → obfuscate → *then* call LLM. Never assemble an outbound payload before obfuscation + the pre-send check.
- **Non-goals:** no vector/semantic RAG, no web UI / HTTP API, no LLM hosting, no production KMS/HA. (PRD §3)

## Current Status
- Overall status: In Progress — Phases 0–9 built; post-build review hardening landed on branch `post-build-review-fixes` (collision fixes, deterministic pre-send backstop, detector recall, DOB precision — outside the ticket structure). **Phase 9 (clinical-facts-visible policy) complete**; P8-T4 (#3 privileged-content block) remains the one open to-do; #5/#6 deferred.
- Current phase: Phase 9 — De-identification policy (clinical facts visible) — Complete.
- Current ticket: none active; P8-T4 (privileged-content block) is the remaining open item.
- Blockers: None
- Done: P0-T1..P8-T3, P9-T1..P9-T4 (P8-T4 open). ruff clean; 186 tests pass on `post-build-review-fixes`.

---

## Phase Breakdown

### Phase 0 — Foundations (PRD M0)
**Goal**
- Scaffolded repo, typed domain models/interfaces, config, async test harness.

**Exit Criteria**
- `pip install` + `pytest` run green on a trivial test; lint configured; mandated package tree exists with typed stubs; entity catalog + strategy map live in config.

**Tickets**
- P0-T1 — Repo scaffold & tooling
  - Objective: create `secure-context-pipeline/` package tree (all mandated modules as packages with `__init__.py`), `pyproject.toml`/`requirements.txt`, lint (ruff) + `pytest`/`pytest-asyncio` config, `.env.example`, `.gitignore` already present.
  - Modules / files: whole layout; `pyproject.toml`, `.env.example`, `tests/`.
  - Depends on: —
  - Acceptance criteria: mandated layout exists (challenge Deliverables); `pytest` green; secrets via `.env` only (PRD §15 code-quality).
  - Commit: one commit on completion, message references P0-T1.
  - Status: Complete
- P0-T2 — Typed domain models & base interfaces
  - Objective: typed dataclasses/Protocols — `EntitySpan{type,category,confidence,start,end}`, `Token`, `AuditEvent`, `Session`, `ObfuscationStrategy` ABC, `VaultProtocol`, `DetectorProtocol`, `LLMClientProtocol`. No logic yet.
  - Modules / files: a `core/` or per-module `types.py`; `obfuscation/strategies/base.py`; `vault/`, `detection/`, `pipeline/` protocols.
  - Depends on: P0-T1
  - Acceptance criteria: fully type-annotated public interfaces (PRD §15); shapes match ARCH §3 contracts; mypy/ruff clean.
  - Commit: references P0-T2.
  - Status: Complete
- P0-T3 — Config: entity catalog + strategy map + settings
  - Objective: config-driven entity catalog (required min + extended, per PRD §7.2), per-entity strategy map (PRD §7.3), and app settings (LLM model, confidence threshold, session TTL). Adding an entity type = config only.
  - Modules / files: `detection/config.py`, `obfuscation/config.py`, `settings.py`.
  - Depends on: P0-T2
  - Acceptance criteria: new entity type via config only, zero changes to obfuscation/vault (PRD §7.2 extensibility; challenge NFR).
  - Commit: references P0-T3.
  - Status: Complete

### Phase 1 — Offline core: detect → obfuscate → vault (PRD M1)
**Goal**
- Given plaintext, produce obfuscated text + a populated session vault, deterministically within a session.

**Exit Criteria**
- Round-trip obfuscate→restore works *offline* (no LLM); deterministic in-session, non-deterministic across sessions; obfuscation of a 2,000-word doc `< 2s` (PRD §10).

**Tickets**
- P1-T1 — Session Vault
  - Objective: per-session encrypted store; `obfuscate(value,entity)->token` (lookup-or-mint via value→token index), `restore(token)->value`, `destroy()`; CSPRNG token IDs, collision-checked, never derived from value; per-session key; cross-session isolation.
  - Modules / files: `vault/` (`vault.py`, `keys.py`).
  - Depends on: P0-T2
  - Acceptance criteria: deterministic in-session / random across (challenge R4, PRD §7.4); entries encrypted; `destroy()` makes restore impossible; lookup `<5ms/token` (PRD §10); Session A inaccessible to Session B (PRD §8 isolation).
  - Commit: references P1-T1.
  - Status: Complete
- P1-T2 — Detection (Presidio)
  - Objective: Presidio analyzer wired with recognizers for required + extended catalog; returns `EntitySpan{type,category,confidence}`; redact-entirely on low confidence.
  - Modules / files: `detection/` (`detector.py`, recognizers).
  - Depends on: P0-T3
  - Acceptance criteria: all required types detected with labeled spans (challenge R2, PRD §11); type+category+confidence returned; low-confidence → redacted (PRD §8 fail-safe).
  - Commit: references P1-T2.
  - Status: Complete
- P1-T3 — Obfuscation strategies
  - Objective: `Tokenization` (`[CATEGORY_ENTITYTYPE_RANDOMID]`) and `Pseudonymization` (realistic surrogates) implementing the base class; pluggable, config-swappable.
  - Modules / files: `obfuscation/strategies/{tokenization.py,pseudonymization.py}`.
  - Depends on: P0-T2, P1-T1
  - Acceptance criteria: two strategies behind shared base, new one = zero harness change (challenge R3/NFR, PRD §7.3, §15); token format correct; pseudonyms preserve entity-type semantics.
  - Commit: references P1-T3.
  - Status: Complete
- P1-T4 — Obfuscation engine
  - Objective: orchestrate detect→per-type strategy selection→vault write→obfuscated text; apply redact fail-safe; consistent in-session tokens.
  - Modules / files: `obfuscation/engine/engine.py`.
  - Depends on: P1-T1, P1-T2, P1-T3
  - Acceptance criteria: principled strategy-per-type (PRD §7.3, DIAGNOSIS=tokenize); same entity→same token in session (challenge "Token Consistency"); 2,000-word obfuscation `<2s` (PRD §10).
  - Commit: references P1-T4.
  - Status: Complete

### Phase 2 — Round-trip with LLM (PRD M2)
**Goal**
- Full obfuscated round-trip: obfuscate context+query → LLM → restore.

**Exit Criteria**
- End-to-end restored answer correct on a sample; outbound payload provably 0-PII; full pipeline `<15s`, de-obf of 500-token response `<500ms` (PRD §10).

**Tickets**
- P2-T1 — LLM provider adapter (OpenAI, async)
  - Objective: async OpenAI client (model `gpt-5.4-nano`, ID from settings/`.env`) behind `LLMClientProtocol`; mockable for tests.
  - Modules / files: `pipeline/llm_client.py`.
  - Depends on: P0-T2
  - Acceptance criteria: async (PRD §8); provider swappable; no key in code (PRD §15); tests run without a live key.
  - Commit: references P2-T1.
  - Status: Complete
- P2-T2 — Context injector + query obfuscation + pre-send guard
  - Objective: obfuscate the **user query** against the same vault; assemble obfuscated context payload; run **pre-send 0-PII audit check**; call LLM.
  - Modules / files: `pipeline/pipeline.py`, `pipeline/presend_check.py`.
  - Depends on: P1-T4, P2-T1
  - Acceptance criteria: query obfuscated, name reuses doc token (PRD §7.5); raw content never in outbound request — verifiable by inspection (challenge R5, success-criteria; ARCH §5 rule 2); pre-send check blocks on any raw value.
  - Commit: references P2-T2.
  - Status: Complete
- P2-T3 — De-obfuscation engine
  - Objective: restore exact tokens + inflected/attached variants; leave tokenless refs untouched; unknown tokens fail safe; no token leaks to user.
  - Modules / files: `deobfuscation/deobfuscator.py`.
  - Depends on: P1-T1, P2-T2
  - Acceptance criteria: tokens restored incl. grammatically inflected forms (challenge R6, PRD §7.6); unknown/partial handled gracefully; 500-token restore `<500ms` (PRD §10).
  - Commit: references P2-T3.
  - Status: Complete

### Phase 3 — Store, sessions, audit, demo (PRD M3)
**Goal**
- Persistent encrypted store, session lifecycle, audit trail, and a demo running the full flow on a fixture.

**Exit Criteria**
- All functional must-haves (PRD §11) pass via the demo on the fixture.

**Tickets**
- P3-T1 — Secure Document Store
  - Objective: upload PDF/DOCX/TXT → text extraction → AES-256 at rest, per-user key via mock-KMS envelope; retrieve only with correct user key.
  - Modules / files: `store/` (`store.py`, `kms_mock.py`, `extract.py`).
  - Depends on: P0-T2
  - Acceptance criteria: encrypted at rest, per-user isolation, retrievable only with user key (challenge R1, PRD §7.1, §11); KMS-compatible design.
  - Commit: references P3-T1.
  - Status: Complete
- P3-T2 — Session lifecycle
  - Objective: login/logout in code; create per-session vault; **purge vault on logout/expiry**; concurrent sessions isolated.
  - Modules / files: `pipeline/session.py` (+ vault wiring).
  - Depends on: P1-T1
  - Acceptance criteria: vault destroyed on logout, later sessions can't access prior mappings (challenge success-criteria, PRD §11); concurrent isolation (PRD §15 tests).
  - Commit: references P3-T2.
  - Status: Complete
- P3-T3 — Audit log
  - Objective: append-only event sink; taxonomy `ENTITY_DETECTED/ENTITY_OBFUSCATED/TOKEN_INJECTED_TO_LLM_CONTEXT/TOKEN_RESTORED/VAULT_DESTROYED` + `direction`; queryable; logging layer **cannot** emit raw values.
  - Modules / files: `audit/` (`audit_log.py`, `events.py`).
  - Depends on: P0-T2
  - Acceptance criteria: every obf/deobf event logged, no original values (challenge R7, PRD §7.7, §11); queryable for compliance.
  - Commit: references P3-T3.
  - Status: Complete
- P3-T4 — Fixture document(s)
  - Objective: author representative fixtures spanning all 4 categories (PII/PHI/legal/financial), incl. repeated entities + a query containing PII.
  - Modules / files: `tests/fixtures/`.
  - Depends on: —
  - Acceptance criteria: covers required entity types; usable by demo + leakage tests (PRD §12 fixture decision).
  - Commit: references P3-T4.
  - Status: Complete
- P3-T5 — End-to-end pipeline wiring + demo script
  - Objective: wire store→session→detect→obfuscate→LLM→deobf→restore with audit at each step; `demo.py` runs upload→login→query→restored answer→logout on the fixture.
  - Modules / files: `pipeline/pipeline.py`, `demo.py`.
  - Depends on: P2-T3, P3-T1, P3-T2, P3-T3, P3-T4
  - Acceptance criteria: end-to-end runs on fixture (PRD §11); demo shows the full round-trip (challenge Submission).
  - Commit: references P3-T5.
  - Status: Complete

### Phase 4 — Hardening, tests, README, reproducibility (PRD M4)
**Goal**
- Mandated tests, leakage/perf verification, README, and `docker-compose up` reproducibility.

**Exit Criteria**
- 5 mandated tests + 100-run leakage check pass; benchmarks met; README complete; `docker-compose up` and `python demo.py` both work.

**Tickets**
- P4-T1 — Mandated test scenarios
  - Objective: happy path, entity-type-not-found, vault miss on de-obf, expired session, concurrent session isolation (async).
  - Modules / files: `tests/`.
  - Depends on: P3-T5
  - Acceptance criteria: all 5 scenarios covered (challenge + PRD §15 code-quality).
  - Commit: references P4-T1.
  - Status: Complete
- P4-T2 — Zero-leakage + performance harness
  - Objective: assert zero raw PII in outbound payloads/logs across **100 runs** on varied fixtures; benchmark tests for the 4 perf targets.
  - Modules / files: `tests/test_leakage.py`, `tests/test_perf.py`.
  - Depends on: P4-T1
  - Acceptance criteria: zero leakage over 100 runs; `<15s`/`<2s`/`<5ms`/`<500ms` (PRD §10, challenge benchmarks).
  - Commit: references P4-T2.
  - Status: Complete
- P4-T3 — README (graded content)
  - Objective: assemble from `docs/readme-draft.md`: positioning, threat model, detection rationale, tokenization-vs-pseudonymization for ≥2 types, known gaps, next-day plan, setup guide.
  - Modules / files: `README.md`.
  - Depends on: P3-T5
  - Acceptance criteria: all 5 required README sections + working setup guide (challenge README Requirements + Submission).
  - Commit: references P4-T3.
  - Status: Complete
- P4-T4 — docker-compose + reproducibility
  - Objective: `docker-compose.yml` stands up the demo reproducibly; document `pip install + python demo.py` path; pin deps + spaCy model download.
  - Modules / files: `docker-compose.yml`, `Dockerfile`.
  - Depends on: P3-T5
  - Acceptance criteria: reviewer can run via `docker-compose up` (challenge Submission, PRD §7.8).
  - Commit: references P4-T4.
  - Status: Complete

### Phase 5 — Observability console (PRD M-obs, tiered — additive)
**Goal**
- Make the security properties visible for the demo/live review. Respect the two-view trust separation (PRD §7.9).

**Exit Criteria**
- Tier 1 renders View A + View B in-terminal; raw values never read from logs; never persisted.

**Tickets**
- P5-T1 — View A: audit timeline (`rich`)
  - Objective: human-readable timeline reading **only** `/audit` (token IDs/types/actions, no raw values).
  - Modules / files: `observability/console.py`.
  - Depends on: P3-T3
  - Acceptance criteria: no raw values; demonstrates HIPAA-auditor story (PRD §7.9 View A, live-review Q5).
  - Commit: references P5-T1.
  - Status: Complete
- P5-T2 — View B: transformation inspector (`rich`)
  - Objective: in-process view — original → detected spans → exact obfuscated payload (+ "0 PII" assertion) → restored output; never persisted; not a vault backdoor.
  - Modules / files: `observability/inspector.py`.
  - Depends on: P3-T5
  - Acceptance criteria: reads live state not logs; respects trust separation (PRD §7.9 View B).
  - Commit: references P5-T2.
  - Status: Complete
- P5-T3 — (Optional, Tier 2) Streamlit ops console
  - Objective: small Streamlit service in docker-compose for **View A only** (read-only over audit store).
  - Modules / files: `observability/streamlit_app.py`, `docker-compose.yml`.
  - Depends on: P5-T1, P4-T4
  - Acceptance criteria: View A only; no raw values; time-permitting (PRD §12 console tier).
  - Commit: references P5-T3.
  - Status: Complete

### Phase 6 — Streamlit ops-console expansion (from `docs/spec.md` — additive)
**Goal**
- Turn the Tier-2 Streamlit console into a demo-grade page: architecture, source
  document(s) incl. a PDF, request flow, audit log with tagged entities
  emphasized, the redacted/obfuscated document, and a round-trip verdict — while
  **preserving the PRD §7.9 trust separation**. `docs/spec.md` is the
  authoritative hard requirement for this phase; PRD §7.9 / §9 + challenge govern
  the cross-cutting invariants (never persist raw values; not a vault backdoor).

**Exit Criteria**
- Console renders all six sections from a **0-PII run manifest** + the audit log;
  the rendered page contains **zero raw values** (test-proven); round-trip
  correctness is shown as a verified verdict (raw original↔restored stays in the
  in-process View B); a PDF fixture is extracted by the store; `docker-compose up`
  serves the expanded console; ruff clean + full suite green.

**Tickets**
- P6-T1 — PDF test fixture + store PDF path
  - Objective: add a PDF rendering of the clinic/legal record under fixtures and
    a loader option; exercise the store's `_extract_pdf` so "source PDF docs used
    for testing" is real.
  - Modules / files: `tests/fixtures/clinic_legal_record.pdf`, `tests/fixtures/__init__.py`, `tests/test_fixtures.py`.
  - Depends on: P3-T1 (store extraction).
  - Acceptance criteria: PDF exists and the store extracts text from it; the demo
    can use it as the source document (spec §Source documents; PRD §7.1).
  - Commit: references P6-T1.
  - Status: Complete
- P6-T2 — 0-PII run manifest (model + builder + reader + fail-closed guard)
  - Objective: a 0-PII manifest written **in-boundary** carrying source metadata,
    the redacted/obfuscated document text + payload, entity tags (type + category
    + token id + offsets over the **obfuscated** text), flow step statuses, and
    the round-trip verdict (bool + entity/mismatch counts). Building is
    fail-closed: assert 0-PII (reuse vault `find_leaks` / `payload_pii_leaks`)
    before returning.
  - Modules / files: `observability/run_manifest.py`, `tests/test_run_manifest.py`.
  - Depends on: P1-T4 (transformations), P2-T2 (find_leaks/guard), P2-T3 (de-obf).
  - Acceptance criteria: manifest carries the spec's 0-PII fields; a test greps a
    built manifest for known raw values and finds none; the verdict is correct on
    a match and a forced mismatch (spec §Scope/§Acceptance; PRD §7.7/§7.9; ARCH §5).
  - Commit: references P6-T2.
  - Status: Complete
- P6-T3 — Demo writes the manifest in-boundary + round-trip verdict
  - Objective: when a manifest path is set, the demo computes the round-trip
    (`deobfuscate(obfuscated_document) == original`), builds + writes the 0-PII
    manifest, and leaves the raw original↔restored side-by-side in the in-process
    View B (`inspector.render_transformation`) — never persisted.
  - Modules / files: `demo.py`.
  - Depends on: P6-T2, P5-T2 (View B), P5-T3 (JSONL/path wiring).
  - Acceptance criteria: demo writes a 0-PII manifest; round-trip verdict computed
    and recorded; View B CLI output unchanged (spec §Implementation Outline; PRD §7.9).
  - Commit: references P6-T3.
  - Status: Complete
- P6-T4 — Streamlit console expansion (six sections) + testable helpers
  - Objective: extend the console with the six sections, reading the manifest +
    audit JSONL; keep UI thin over pure, testable helpers (manifest load,
    redacted-text highlight rows, flow rows) added to `observability/console.py`;
    `streamlit` stays lazy-imported / optional.
  - Modules / files: `observability/streamlit_app.py`, `observability/console.py`, `tests/test_console.py`.
  - Depends on: P6-T2, P6-T3.
  - Acceptance criteria: six section headers render; `AppTest` asserts **no raw
    value** on the page + verdict shown; empty-manifest guidance; round-trip
    mismatch shown prominently (spec §Acceptance/§Edge Cases; PRD §7.9 View A).
  - Commit: references P6-T4.
  - Status: Complete
- P6-T5 — docker-compose manifest wiring + docs
  - Objective: put the manifest on the shared volume so the console reads what the
    demo wrote; document the expanded console + the View A/B persistence boundary.
  - Modules / files: `docker-compose.yml`, `README.md`, `docs/PRD.md` (§7.9 note).
  - Depends on: P6-T4, P4-T4 (docker).
  - Acceptance criteria: `docker-compose up` serves the expanded console reading
    the manifest from the shared volume; docs updated (spec §Validation Plan).
  - Commit: references P6-T5.
  - Status: Complete

### Phase 7 — Interactive secure-store operator console (challenge R1 — additive)
**Goal**
- A **privileged operator console** (separate from the shareable View A console)
  that exercises the Secure Store (challenge R1) interactively: upload PDF/DOCX/TXT
  (encrypted at rest, AES-256, per-user key, mock KMS), list the user's stored
  documents in a dropdown, pick one + a query, and run the pipeline to obfuscate
  it. Session-only / in-memory persistence. Preserves PRD §7.9: this surface is
  in-boundary/privileged (it ingests raw data and runs obfuscation), kept
  distinct from the shareable read-only audit console.

**Exit Criteria**
- Upload → encrypted store → dropdown of the user's docs → choose → obfuscate works
  in Streamlit; per-user isolation holds; raw values appear only on this clearly
  labeled privileged surface (never on the shareable console); ruff clean, suite green.

**Tickets**
- P7-T1 — Store: filename + per-user `list_documents`
  - Objective: track each document's filename and add `list_documents(user_id)`
    returning the caller's own docs (id + filename); extend `DocumentStoreProtocol`
    + add `core.models.DocumentInfo`.
  - Modules / files: `store/store.py`, `core/models.py`, `core/protocols.py`, `tests/test_store.py`.
  - Depends on: P3-T1.
  - Acceptance criteria: list is per-user (isolation preserved), carries filenames
    (challenge R1; PRD §7.1).
  - Commit: references P7-T1.
  - Status: Complete
- P7-T2 — Privileged operator console (upload → store → dropdown → obfuscate)
  - Objective: a full-stack Streamlit app: upload widget (PDF/DOCX/TXT) → `store.put`
    → dropdown from `list_documents` → pick + query → `SecurePipeline.ask`, showing
    the in-boundary transformation (privileged: may show raw) + audit. Components
    persisted in `st.session_state`; detector cached.
  - Modules / files: `observability/operator_app.py`, `tests/test_operator_app.py`.
  - Depends on: P7-T1, P3-T5 (SecurePipeline), P5-T2 (inspector helpers).
  - Acceptance criteria: upload→store→dropdown→obfuscate flow works; clearly labeled
    privileged/in-boundary; per-user isolation; AppTest renders without error.
  - Commit: references P7-T2.
  - Status: Complete
- P7-T3 — Wire deps/docs (+ optional compose service)
  - Objective: ensure the operator app's deps (full stack + streamlit) are
    documented/runnable; README dev instructions; optional docker-compose service.
  - Modules / files: `README.md`, `pyproject.toml`, `docker-compose.yml` (optional).
  - Depends on: P7-T2.
  - Acceptance criteria: documented run path; the shareable console stays light/unchanged.
  - Commit: references P7-T3.
  - Status: Complete

### Phase 8 — Semantic obfuscation (from `docs/USE-CASES.md` open issues — additive)
**Goal**
- Move from "redact identifiers" toward "hide identity, preserve meaning": keep
  context useful to the LLM (PRD §1, USE-CASES.md). Triage of the 6 open issues
  in USE-CASES.md "Recommended handling".

**Exit Criteria**
- Low-confidence redactions keep category context; clinical/financial *facts* can
  be kept visible by config; identity-bearing attributes can be generalized
  (age/range/region) rather than only tokenized. No regression; ruff + suite green.

**Tickets**
- P8-T1 — Typed redaction fallback (issue #4)
  - Objective: replace bare `[REDACTED]` with `[REDACTED_<CATEGORY>]` so a
    low-confidence redaction keeps its role.
  - Modules / files: `obfuscation/engine/engine.py`, `tests/test_engine.py`.
  - Depends on: P1-T4.
  - Acceptance criteria: marker carries category, never the raw value; not vaulted (USE-CASES.md #4).
  - Commit: references P8-T1.
  - Status: Complete
- P8-T2 — Visible-types toggle (issue #2)
  - Objective: `VISIBLE_ENTITY_TYPES` config (default empty) lets a deployment keep
    facts (DIAGNOSIS/MEDICATION/LAB_RESULT) visible while identity stays obfuscated.
  - Modules / files: `obfuscation/config.py`, `obfuscation/engine/engine.py`, `tests/test_engine.py`.
  - Depends on: P1-T4.
  - Acceptance criteria: default unchanged (everything obfuscated); a configured
    visible type is left in place, not transformed/audited (USE-CASES.md #2).
  - Commit: references P8-T2.
  - Status: Complete
- P8-T3 — `GENERALIZE` strategy (issue #1)
  - Objective: a third strategy (DOB→age band, amount→range, address→region) behind
    the strategy base class; map appropriate types to it.
  - Modules / files: `obfuscation/strategies/generalization.py`, `obfuscation/config.py`, `core/models.py` (Strategy enum), tests; **see `docs/spec.md`**.
  - Depends on: P1-T3, P1-T4.
  - Acceptance criteria: per `docs/spec.md` (incl. the one-way vs. hybrid-reversibility decision); PRD §7.3.
  - Commit: references P8-T3.
  - Status: Complete
- P8-T4 — Minimal privileged-content policy block (issue #3)
  - Objective: detect privileged-section markers ("ATTORNEY WORK PRODUCT",
    "CASE STRATEGY", "PRIVILEGED & CONFIDENTIAL") and **block the external LLM
    call** (or refuse to send that section) rather than obfuscate-and-send. Full
    routing (local model / approval / abstraction) stays production/next-day.
  - Modules / files: `detection/` (section marker) + `pipeline/presend_check.py`
    or `pipeline/pipeline.py` (policy gate); tests.
  - Depends on: P2-T2 (pre-send guard), P1-T2 (detection).
  - Acceptance criteria: a doc/section with a privileged marker is **not sent**
    externally (fail-closed); non-privileged content unaffected (USE-CASES.md #3,
    challenge Legal Privilege scope; ARCH §5).
  - Commit: references P8-T4.
  - Status: Todo
- Deferred (USE-CASES.md): #5 compute-locally pattern, #6 task-aware obfuscation.

### Phase 9 — De-identification policy: clinical facts visible by default (HIPAA Safe Harbor alignment)
**Goal**
- Apply the obfuscation policy correctly per HIPAA's de-identification standard
  (45 CFR §164.514(b), Safe Harbor): the **18 identifiers** (name, dates, MRN,
  SSN, address, account/contact, …) are what make a record PHI — **diagnoses,
  medications, and lab results are not on that list**. Once identity is removed,
  clinical facts are de-identified and should stay **visible** so the LLM can
  reason. This realizes the product's approach ("useful for reasoning, useless
  for re-identification") and flips P8-T2's `VISIBLE_ENTITY_TYPES` from the
  conservative empty default to the clinical facts.
- **Boundary-policy note (refines ARCH §5 #1):** identifiers still never leave
  the boundary; *de-identified clinical facts* are permitted out **by policy**,
  per type, configurable. Identifiers embedded in clinical narrative are still
  detected and obfuscated.

**Exit Criteria**
- By default `DIAGNOSIS`/`MEDICATION`/`LAB_RESULT` pass through visible while every
  identifier (NAME/DOB/MRN/SSN/ADDRESS/EMAIL/PHONE/…) stays obfuscated; the
  pre-send backstop and the 100-run leakage harness treat visible clinical facts
  as intentional (not leaks) while still proving zero **identifier** leakage; docs
  state the policy, HIPAA grounding, and caveats. ruff clean + suite green.

**Tickets**
- P9-T1 — Flip `VISIBLE_ENTITY_TYPES` default to clinical facts
  - Objective: set `VISIBLE_ENTITY_TYPES = {DIAGNOSIS, MEDICATION, LAB_RESULT}`
    (was empty); rewrite the rationale comment to cite Safe Harbor (clinical facts
    aren't among the 18 identifiers) and the caveats; keep per-deployment override.
  - Modules / files: `obfuscation/config.py`, `tests/test_engine.py`.
  - Depends on: P8-T2.
  - Acceptance criteria: clinical facts left in place by default; identity types
    still obfuscated; per-type override preserved (HIPAA §164.514(b); PRD §7.3).
  - Commit: references P9-T1.
  - Status: Complete
- P9-T2 — Wire `visible_types` through the pre-send re-detection backstop
  - Objective: pass the engine's visible types into `assert_detected_values_obfuscated`
    so an intentionally-visible clinical fact surviving in the payload does not
    trigger a false block; the vault guard is unaffected (visible types aren't vaulted).
  - Modules / files: `pipeline/pipeline.py`, `pipeline/presend_check.py` (param exists), `tests/test_pipeline.py`.
  - Depends on: P9-T1, P2-T2.
  - Acceptance criteria: a visible clinical fact surviving in the payload does not
    raise `PreSendDetectionError`; a real identifier surviving still blocks (ARCH §5 #2).
  - Commit: references P9-T2.
  - Status: Complete
- P9-T3 — Update the zero-leakage harness to the new policy
  - Objective: the 100-run leakage test must stop treating clinical facts
    (diagnosis) as must-not-leak secrets; it must still assert every **identifier**
    is absent from the outbound payload and the audit log.
  - Modules / files: `tests/test_leakage.py`.
  - Depends on: P9-T1.
  - Acceptance criteria: zero **identifier** leakage over 100 runs; clinical facts
    permitted in payload; audit still raw-value-free (challenge zero-leakage; ARCH §5 #3).
  - Commit: references P9-T3.
  - Status: Complete
- P9-T4 — Docs: policy, rationale, caveats
  - Objective: record the de-identification policy and its HIPAA grounding plus the
    caveats — rare-diagnosis re-identification risk (Safe Harbor "no actual
    knowledge"), heightened-protection categories (42 CFR Part 2 substance use,
    HIV/behavioral-health), and that identifiers in clinical narrative are still
    removed.
  - Modules / files: `docs/implementation-notes.md`, `STRATEGY.md`, `README.md` (threat model / known gaps).
  - Depends on: P9-T1, P9-T2, P9-T3.
  - Acceptance criteria: docs state the policy + rationale + caveats with no
    overclaim; STRATEGY.md reflects that the approach is now applied to clinical facts.
  - Commit: references P9-T4.
  - Status: Complete

---

## Dependency Order
1. P0-T1
2. P0-T2
3. P0-T3
4. P1-T1
5. P1-T2
6. P1-T3
7. P1-T4
8. P2-T1
9. P2-T2
10. P2-T3
11. P3-T1
12. P3-T2
13. P3-T3
14. P3-T4
15. P3-T5
16. P4-T1
17. P4-T2
18. P4-T3
19. P4-T4
20. P5-T1
21. P5-T2
22. P5-T3 *(optional)*
23. P6-T1
24. P6-T2
25. P6-T3
26. P6-T4
27. P6-T5
28. P7-T1
29. P7-T2
30. P7-T3
31. P8-T1
32. P8-T2
33. P8-T3
34. P8-T4 *(to-do)*
35. P9-T2 *(accommodations landed before the flip to keep tests green)*
36. P9-T3
37. P9-T1 *(the flip)*
38. P9-T4

*Parallelizable where convenient:* P1-T2 (detection) is independent of P1-T1/T3; P3-T1/T3/T4 are independent of each other; P4-T3 (README) can start once P3-T5 lands. In Phase 6, P6-T1 (PDF fixture) is independent of P6-T2.

## Recommended Next Step
- **P8-T4 — minimal privileged-content policy block (issue #3)** — the one open
  to-do; the remaining security-significant item. (Phase 9 de-identification
  policy is now complete.)
- Follow-up: sync README §2/§4 with the review-fix branch (recall recognizers for
  SETTLEMENT_TERMS / TRANSACTION / LAB_RESULT, DOB precision) — see
  docs/implementation-notes.md.
- Run paths: `docker-compose up`, `python demo.py`, operator console
  (`streamlit run …/operator_app.py`).

## Deferred / Out of Scope
- Vector/semantic RAG, embeddings, vector DB (PRD §3 non-goals).
- Web UI / production HTTP API + auth (PRD §3, §7.8).
- Real KMS/HSM, key rotation, HA/multi-region (PRD §3; README "next-day").
- Tamper-evident audit / payload digest, k-anonymity, recall-eval harness (README "next-day").
- Tier 2 Streamlit console unless time remains (P5-T3).

## Update Rules
After each implementation pass:
- Update ticket status only as Todo / In Progress / Complete / Blocked.
- Update Current Status and the next recommended ticket.
- Record blockers briefly.
- **One ticket = one git commit** (project CLAUDE.md), message references the ticket; run lint/tests before committing.
- Log off-spec decisions / deviations / tradeoffs in **`docs/implementation-notes.md`**.
- Do NOT add new scope unless the docs change.
