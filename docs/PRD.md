# RAG-Shield — Product Requirements Document

**Status:** Draft v0.3
**Last updated:** 2026-05-21
**Stack:** Python 3.10+ (asyncio throughout)
**Owner:** jmwolberg@gmail.com

> **Source of truth:** `docs/challenge.md` (YourAI "Secure Context Pipeline"
> take-home, **8–10 hours**, Senior · Security/AI track). That document is
> **authoritative and confidential** — where this PRD conflicts with it, the
> challenge wins. This PRD is our interpretation, scoping, and design intent.
>
> **Naming:** "RAG-Shield" is our working name / repo. The mandated deliverable
> package is **`secure-context-pipeline`**.
>
> Sections marked **[DECISION]** are choices that are ours to make (and to
> justify in the README); **[ASSUMPTION]** are working defaults.

---

## 1. Summary

The Secure Context Pipeline lets users bring highly sensitive documents into AI
workflows **without raw PII/PHI/privileged content ever leaving our infra in a
form a provider can read or reconstruct**. It sits between YourAI's document
store and external LLM APIs and runs the full round-trip:

```
detect → obfuscate → call LLM → restore
```

The obfuscated context must retain enough semantic structure for the LLM to
reason well; the response is transparently restored before the user sees it.

**Core invariant:** reversible *within* a session, **irreversible across
sessions**. If the vault is destroyed, originals cannot be recovered from tokens
alone — a security guarantee, not a bug.

---

## 2. Problem & Motivation

Professionals (physicians, attorneys, financial advisors, compliance officers)
need AI over medical records, legal files, and financial disclosures. Contracts
promising zero retention from providers are **not a sufficient control** — we
need a *technical* guarantee that raw sensitive data never leaves trusted infra.

---

## 3. Scope (constrained by an 8–10h budget)

### In scope
The seven mandated components (§7) + tests + docker-compose + README, exercised
end-to-end by a demo script on a fixture document.

**Framing:** a *compliance-aligned secure-context-pipeline **prototype*** that
demonstrates the core technical controls — explicitly **not** a fully
HIPAA/SOC 2/ABA-compliant production system. Position it as secure AI
**middleware**, not a RAG chatbot. State this in the README to set reviewer
expectations.

### Non-goals
- Building RAG semantic/vector retrieval (the pipeline is document-centric —
  see §6.1). No vector DB, no embeddings.
- A *user-facing application* UI or production HTTP API. **Exception:** a
  lightweight **observability / ops console** (CLI-first) is in scope as a demo
  aid to make security properties visible — see §7.9.
- Hosting/fine-tuning LLMs.
- Production KMS, HA, multi-region — design must be *compatible*, not built.

---

## 4. Sensitive Data Categories (from brief)

| Category | Examples | Regulatory scope |
|---|---|---|
| PII | name, SSN, DOB, address, email, phone | GDPR, CCPA, COPPA |
| PHI | diagnoses, medications, MRN, insurance IDs, labs | HIPAA |
| Legal Privilege | case strategy, client identity, settlement terms | Attorney-Client, Work Product |
| Financial PII | account numbers, tax IDs, transaction history | GLBA, SOX, PCI-DSS |

---

## 5. Target Users

Physicians, attorneys, financial advisors, compliance officers — and the
**security/compliance reviewer** who must *prove* (via the audit log) that no
sensitive data was transmitted.

---

## 6. Architecture (mirrors the brief)

```
            YOURAI INFRASTRUCTURE (trusted)
   [User upload: PDF/DOCX/TXT]
        │
        ▼
   [Secure Document Store] ── encrypted at rest (AES-256), per-user key
        │
        ▼
   [Detector] ── NER + rules → entity spans {type, confidence}
        │
        ▼
   [Obfuscation Engine] ── strategy per entity type; token map → Session Vault
        │
        ▼
   [Obfuscated Context] ──────────────► External LLM (OpenAI · gpt-5.4-nano)
   [LLM Response w/ tokens] ◄──────────
        │
        ▼
   [De-obfuscation Engine] ── vault lookup + token (incl. inflected) replacement
        │
        ▼
   [Restored Response] → user sees original values
        + [Audit Log] records every obfuscation/de-obfuscation event (no raw values)
```

### 6.1 What "retrieval" means here
The brief's "LLM Context Injector" *assembles obfuscated document chunks into a
context payload*. So retrieval = **fetch + decrypt the stored document, then
chunk it** — not semantic search over a corpus. This matches the per-*document*
performance benchmarks and keeps us inside the time budget.

### 6.2 Two distinct encrypted stores — keep them named apart
The brief overloads the word "vault" (the diagram calls the doc store a
"per-user vault"; component 4 is the "Session Vault"). We will consistently say:
- **Document Store** (`/store`) — encrypted documents, per-*user* key.
- **Session Vault** (`/vault`) — token↔original map, per-*session* key.

They share a trust boundary but have different lifecycles and key scopes.

---

## 7. Functional Requirements (the 7 mandated components)

### 7.1 Secure Document Store (`/store`)
- Upload **PDF, DOCX, TXT**; extract text.
- Encrypt at rest with **AES-256**; each user isolated by a **unique key**.
- Retrievable **only with the correct user key**.
- **[DECISION]** Mock KMS now, KMS-compatible interface (envelope encryption:
  per-doc data key wrapped by a per-user key from a mock KMS).
- **[DECISION]** Backend: SQLite+SQLCipher *or* encrypted file store (lowest
  friction for a take-home; Postgres is overkill).

### 7.2 Detector (`/detection`)
- **Required minimum (authoritative — `docs/challenge.md`):** `NAME`, `SSN`,
  `DOB`, `EMAIL`, `PHONE`, `MRN`, `DIAGNOSIS`, `ACCOUNT_NUMBER`, `CASE_ID`.
- **Extended catalog (value-add via the same config mechanism)** to cover all
  four categories credibly:
  - **PII:** `NAME`, `SSN`, `DOB`, `ADDRESS`, `EMAIL`, `PHONE`
  - **PHI:** `MRN`, `DIAGNOSIS`, `MEDICATION`, `INSURANCE_ID`, `LAB_RESULT`
  - **LEGAL:** `CLIENT_IDENTITY`, `CASE_ID`, `SETTLEMENT_TERMS`, `CASE_STRATEGY`
  - **FIN:** `ACCOUNT_NUMBER`, `TAX_ID`, `TRANSACTION`/financial-disclosure data
  - *Free-text legal-privilege classes need semantic/heuristic detection
    (keywords, section headings, doc-type hints), not just regex — treat the
    hardest as best-effort and note in README.*
- Return spans with **type, category (PII/PHI/LEGAL/FIN), and confidence**.
- **Extensibility (hard):** adding an entity type (e.g. `PASSPORT_NUMBER`) is a
  **detector-config change only** — zero changes to obfuscation or vault.
- **[DECISION ✓]** Engine: **Microsoft Presidio** (NER via spaCy + pattern
  recognizers + custom recognizers + confidence scores; config-driven custom
  entities directly satisfy the extensibility bar). README must still justify
  accuracy vs. latency vs. cost.

### 7.3 Obfuscation Engine + Strategies (`/obfuscation/{engine,strategies}`)
- **Two strategies behind a shared base class** (adding one touches zero harness
  code), **swappable via config**:
  - **Tokenization** — typed opaque tokens like `[PHI_NAME_a3f2]`, meaningless
    without the vault.
  - **Pseudonymization** — realistic synthetic substitutes that **preserve
    entity-type semantics** (a fake name stays a plausible name) for LLM
    reasoning.
- **Token format (locked):** `[CATEGORY_ENTITYTYPE_RANDOMID]`, CATEGORY ∈
  {`PII`,`PHI`,`LEGAL`,`FIN`} — e.g. `[PHI_NAME_a3f2]`, `[PII_SSN_b819]`,
  `[LEGAL_CLIENT_d19a]`, `[FIN_ACCOUNT_83aa]`. Carries *type* info for reasoning;
  `RANDOMID` is **random per session**, never derived from the value.
- **Token-generation security rule (gap closed):** a token must **never encode
  or be reversibly derived from the original value**. Do **not** deterministically
  hash the raw value (small spaces like SSN are brute-forceable). Within-session
  consistency comes from the **vault's value→token index** (lookup-or-mint), not
  hashing; cross-session randomness + vault destruction give irreversibility
  (§7.4). Mint IDs with a CSPRNG and **collision-check** within the session.
- **Strategy selection is principled per entity type** (justified in README):
  **[DECISION ✓]**
  - **Tokenize** identifiers with no semantic value to the model:
    `SSN`, `MRN`, `ACCOUNT_NUMBER`, `CASE_ID`, and **`DIAGNOSIS`**.
  - **Pseudonymize** entities whose realistic shape aids LLM reasoning:
    `NAME`, `DOB`, address, `EMAIL`, `PHONE`.
  - **`DIAGNOSIS` = tokenize.** Rationale (for README / live-review Q3):
    pseudonymizing to a *different real* diagnosis would make the model reason
    about the wrong condition (clinically wrong output), and pseudonymized PHI
    carries high re-identification risk. An opaque token is the safer, more
    defensible choice; we accept the reduced clinical-reasoning fidelity.

### 7.4 Session Vault (`/vault`)
- Bidirectional token↔original map, **scoped to a user session**, **entries
  encrypted**.
- **Deterministic within a session** (same entity → same token);
  **non-deterministic across sessions**.
- **Purged on session expiry or explicit logout.**
- **Isolation (hard):** Session A's vault is **cryptographically inaccessible**
  to Session B, even for the same user → per-session encryption key.
- Vault lookup **< 5ms/token** (benchmark).
- **Within-session consistency via a value→token index** (same value reuses its
  token so the LLM keeps one referent); a reverse token→value map drives
  restoration. **No two tokens map to different originals** in a session
  (collision-checked).
- **Irreversibility invariant:** tokens are random (or HMAC'd with a
  **session-only secret destroyed on teardown**); destroying the vault
  (logout/expiry) destroys both maps + the secret → originals unrecoverable from
  tokens alone. This *is* the mechanism behind "reversible in-session,
  irreversible across sessions."

### 7.5 LLM Context Injector / Forwarding (`/pipeline`)
- Assemble obfuscated chunks into a context payload; call **OpenAI**
  (**[DECISION ✓]** model **`gpt-5.4-nano`**; model ID lives in `.env`/config,
  behind a swappable `LLMClientProtocol`) async.
- **The user query is obfuscated too (gap closed).** "Summarize John Smith's lab
  results" → "Summarize `[PII_NAME_a3f2]`'s lab results" **using the same session
  vault**, so a name in the query maps to the *same* token as in the document
  context and the LLM connects them.
- **Raw content must never appear in the outbound request** (context *or* query).
- **Pre-send audit check**: verify zero raw values in the payload before sending
  (a guardrail, not just a test).

### 7.6 De-obfuscation Engine (`/deobfuscation`)
- Parse LLM response; restore tokens from the vault before returning.
- **Restoration scope (decided — resolves prior open question):**
  - **Restore** exact tokens **and inflected/attached variants** —
    possessive/punctuation-adjacent forms (`[PII_NAME_a3f2]'s`, trailing `,` `.`
    quotes, parentheses).
  - **Do NOT infer** a value for a *tokenless* generic reference ("the patient",
    "the client") — ambiguous, could fabricate. Safe fallback only.
- Edge cases: partial matches, **unknown tokens fail safe** (left/flagged, never
  guessed); **no token may leak to the user**.
- 500-token response restored in **< 500ms** (benchmark).

### 7.7 Audit Log (`/audit`)
- Log every event with: `timestamp`, `session_id`, `entity_type`, `token`,
  `event`, `direction`. **Queryable for compliance.**
- **Event taxonomy:** `ENTITY_DETECTED`, `ENTITY_OBFUSCATED`,
  `TOKEN_INJECTED_TO_LLM_CONTEXT`, `TOKEN_RESTORED`, `VAULT_DESTROYED`
  (extensible); `direction` ∈ {`INBOUND`,`OUTBOUND`}.
- Optional hardening (next-day): log a **hash/digest of the outbound payload** +
  pre-send-scan result per call → ties the record to the exact bytes sent
  (closes the HIPAA-proof gap, live-review Q5).
- **No original values, ever** — token IDs only. Hard requirement; enforced in
  the logging layer, not left to discipline.

### 7.8 Interface (corrected)
- **No web UI and no HTTP API are required.** The deliverable layout has no
  server/api/web dir; reviewers run via **`docker-compose up`** or
  **`pip install + python demo.py`**.
- Interface = a clean **programmatic pipeline API** + a **demo script/notebook**
  that runs the full round-trip on the fixture and shows upload → login →
  query → restored answer → logout (vault purge).
- Sessions / login / logout are modeled **in code**, not a web auth flow.

### 7.9 Observability / Ops Console (`/observability` — demo aid, additive)
Purpose: make the security properties **visible** during the demo and the
45-min live review. Not rubric-scored, but it *showcases* the scored dimensions
(esp. "verifiable by inspection" / Security 30%, and de-obfuscation
correctness). It is **additive** to the mandated layout and must not weaken any
guarantee.

**Hard constraint — two views at two trust levels (never merged):**
- **View A — Compliance / audit timeline.** Reads **only** the `/audit` log.
  Renders a human-readable event stream: timestamp, session ID, entity **type**,
  **token**, action. **No original values** (the log doesn't contain them).
  This is the "log-parsing ops console"; safe to show anyone; demonstrates the
  HIPAA-auditor story (live-review Q5).
- **View B — Transformation inspector.** Reads **live in-session pipeline state
  inside the trust boundary** (the demo process) — **not** logs. Shows
  original doc → highlighted detected spans → **the exact obfuscated payload
  sent to the LLM** (with an automated **"0 PII in payload"** assertion =
  "verifiable by inspection") → raw LLM response w/ tokens → restored output.
  Clearly labeled privileged/in-boundary; **never persisted** to any sink.

**Non-negotiables:** the console must not become a vault backdoor (no decrypting
a vault outside its owning session) and must never write raw values anywhere.

**[DECISION — tiered]**
- **Tier 1 (default):** render both views in-terminal via `rich`, inside
  `python demo.py`. No frontend stack; reproducible; review-friendly.
- **Tier 2 (optional, time-permitting):** small **Streamlit** service in
  docker-compose for **View A only** (read-only over the audit store). View B
  stays in-process. *(Pending your call — see §12.)*

**Persistence boundary (Tier-2 expansion — see `docs/spec.md`, Phase 6).** The
shareable Streamlit console may read a **0-PII run manifest** in addition to the
audit log. The manifest is written *in-boundary* by the pipeline and carries only
safe-to-share fields: source-document **metadata**, the **obfuscated** document +
payload (already destined for the external LLM), entity tags (type + token id +
offsets over the *obfuscated* text), flow statuses, and a round-trip **verdict**
(boolean + counts). It must **never** contain raw original/restored text — that
side-by-side is View B only, in-process, never persisted. Manifest building is
fail-closed (it refuses to write if any raw value would be persisted).

---

## 8. Non-Functional Requirements (from brief)

- **Async everywhere:** all storage reads, LLM calls, and vault I/O
  non-blocking (`asyncio`, `pytest-asyncio`).
- **Extensibility & strategy swappability:** config-only (§7.2, §7.3).
- **Zero PII in transit:** outbound payload inspection shows no recognizable
  sensitive content.
- **Vault isolation:** cross-session cryptographic inaccessibility.
- **Graceful entity degradation (resolves prior fail-safe question):** if an
  entity can't be detected with sufficient confidence, **redact it entirely** —
  never pass through unmasked.

---

## 9. Security Requirements & Threat Model

### Must hold
- Raw sensitive values never in: outbound LLM requests, logs, traces, or audit.
- AES-256 at rest; per-user key (store) and per-session key (vault); no
  home-rolled crypto (`cryptography` / Fernet / AES-GCM only).
- Reversible in-session, irreversible cross-session.

### Threats (also the live-review topics — see §14)
- **T1 Detection gap** → leak. *Mitigation:* layered detectors, recall bias,
  redact-on-low-confidence.
- **T2 Vault as single high-value target.** *Mitigation:* per-session key,
  encrypted entries, TTL/purge, least privilege; production controls noted in
  README.
- **T3 Inference / re-identification from pseudonymization** — adversary with
  obfuscated doc + response. *Mitigation:* cross-session non-determinism,
  careful strategy selection for high-risk types (e.g. `DIAGNOSIS`).
- **T4 Co-reference** — model refers to an entity *without* the token ("the
  patient's condition"). *Mitigation:* documented gap + best-effort handling.
- **T5 Token leakage to user / logs.** *Mitigation:* unknown-token handling +
  logging that cannot serialize raw values.

---

## 10. Performance Benchmarks (hard targets)

- Full pipeline, 2,000-word doc: **< 15s**.
- Obfuscation engine alone, 2,000-word doc: **< 2s**.
- Vault lookup per token: **< 5ms**.
- De-obfuscation of 500-token response: **< 500ms**.
- **Zero PII leakage across 100 automated runs** on varied fixtures.

---

## 11. Success Criteria (functional must-haves)

- [ ] PII/PHI doc uploaded, stored encrypted, retrievable only with correct user key.
- [ ] All specified entity types detected with labeled spans before any LLM call.
- [ ] Outbound payload has zero original PII/PHI — verifiable by inspection.
- [ ] LLM response tokens fully restored to originals for the user.
- [ ] Vault destroyed on logout; later sessions can't access prior mappings.
- [ ] Audit log captures all events with no original values.
- [ ] End-to-end pipeline runs on the provided fixture document.

---

## 12. Open Questions (remaining — most prior ones resolved by the brief)

> Resolved: detection engine (**Presidio**), strategy-per-entity map (§7.3,
> `DIAGNOSIS`=tokenize), fixture (**we author fixtures**), **restoration/co-ref
> scope (§7.6 MVP rule)**, **token format + generation mechanism (§7.3/§7.4)**,
> **query obfuscation (§7.5)**, **audit taxonomy (§7.7)**, plus the earlier batch
> (deployment/UI, fail-safe, token scheme, entity set, key models).

1. **Vault backend** — SQLCipher vs. encrypted-file vs. in-memory+encrypted.
   (Per-session key *derivation* is now set in §7.4; the storage backend is the
   remaining open part.)
2. **LLM key** — provided test key or your own OpenAI key (`OPENAI_API_KEY`)?
3. **Observability console flavor** — Tier 1 CLI (`rich`) only, or also the
   Tier 2 Streamlit ops console? (§7.9; pending your call.)

---

## 13. Milestones (scoped to 8–10h)

- **M0 — Foundations:** repo + `secure-context-pipeline` layout, env/.env, async
  test harness, base interfaces (typed), CI-lite (lint+pytest).
- **M1 — Detect → obfuscate → vault (offline):** detector, both strategies +
  base class, session vault with determinism/isolation. Hit the <2s budget.
- **M2 — Round-trip:** context injection + OpenAI call (`gpt-5.4-nano`) +
  pre-send audit check + de-obfuscation (incl. inflected forms) + restore.
- **M3 — Store + sessions + audit:** encrypted per-user store, login/logout
  lifecycle (vault purge), audit log (no raw values), demo script on fixture.
- **M4 — Hardening + README:** the 5 mandated tests (happy path, entity-not-
  found, vault miss, expired session, concurrent isolation), 100-run leakage
  check, README (threat model, detection rationale, tokenization-vs-pseudonym
  comparison for ≥2 types, known gaps, next-day plan).
- **M-obs (interleaved, tiered) — Observability console:** Tier 1 `rich`
  in-terminal Views A+B ship with the demo (cheap); Tier 2 Streamlit only if
  time remains. Must respect the §7.9 two-view trust separation.

---

## 14. Live-Review Prep (drives README "Critical Thinking", 10%)

Be ready to answer (from brief):
1. 50-page brief, 200 entities — bottlenecks & scaling.
2. Co-reference: "the patient's condition" with no token present.
3. Inference: what an adversary infers from obfuscated doc + response; how
   non-determinism limits it.
4. Vault threat model + production-grade controls.
5. HIPAA auditor: what the audit log proves over 30 days, and remaining gaps.
6. Why cross-session non-determinism is a *security requirement*, not a
   preference.

---

## 15. Evaluation Rubric (authoritative — now complete)

| Dimension | Wt | What they look for |
|---|---:|---|
| **Security Architecture** | 30% | Vault credible under adversarial review. Encryption applied correctly, not just present. Zero PII through the LLM request. Vault session-scoped & purged on expiry. Can articulate the threat model. |
| **Obfuscation Quality** | 25% | Tokenization deterministic within session, non-deterministic across. Pseudonymization preserves entity-type semantics (a fake name stays a plausible name). Strategy selection principled, not arbitrary. |
| **De-obfuscation Correctness** | 20% | All token references restored, including grammatically inflected forms. No tokens leak to user. Partial matches & unknown tokens handled gracefully. |
| **Code Quality** | 15% | Typed interfaces throughout. Strategies pluggable without harness changes. Async I/O everywhere. Tests cover happy path + failure modes. No secrets in code or logs. |
| **Critical Thinking** | 10% | README shows awareness of inference attacks, vault as a high-value target, re-identification risk from pseudonymization, and the semantic-quality tradeoff. |

### Code-quality hard requirements
Typed public interfaces; shared strategy base class (new strategy = zero harness
change); secrets via env/`.env` only (none committed); tests cover happy path,
entity-not-found, vault miss on de-obfuscation, expired session, concurrent
session isolation; async for all LLM/vault/store I/O; **logging emits token IDs
only — never original values (hard requirement).**

### Tech stack (required/accepted)
Python 3.10+ (asyncio); detection via spaCy/Presidio/Comprehend/LLM (justify);
crypto via `cryptography`/Fernet/AES-GCM (no DIY primitives); **OpenAI
(`gpt-5.4-nano`)**, provider-swappable (Anthropic also acceptable); storage
SQLite+SQLCipher / Postgres / encrypted file store; pytest +
pytest-asyncio; Docker.
