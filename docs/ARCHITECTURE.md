# Architecture — Secure Context Pipeline (RAG-Shield)

**Status:** Draft v0.2 (tracks PRD v0.3)
**Related:** `docs/challenge.md` (authoritative brief) · `docs/PRD.md` (scope &
decisions) · `docs/live-review-prep.md` · `docs/readme-draft.md`

---

## 1. Project Overview

A **Secure Context Pipeline** that lets users run external LLMs over highly
sensitive documents (PII / PHI / legal-privilege / financial) **without raw
sensitive data ever leaving the trust boundary in a reconstructable form**.

It performs the full round-trip:

```
detect → obfuscate → call LLM → restore
```

**Core invariant:** reversible *within* a session, **irreversible across
sessions**. Destroying a session vault makes its tokens permanently
unrecoverable — by design.

This is an 8–10h take-home; scope is the seven mandated components + tests +
demo, deliberately not a production system. Interface is a **demo script** (no
web UI / HTTP API); an additive **observability console** makes the security
properties visible.

---

## 2. Tech Stack

| Concern | Choice | Notes |
|---|---|---|
| Language | **Python 3.10+**, `asyncio` throughout | All I/O non-blocking (hard NFR) |
| Detection | **Microsoft Presidio** (spaCy NER + recognizers) | Local/in-boundary; cloud/LLM detection would leak PII. Config-driven custom entities |
| Crypto | `cryptography` (AES-256-GCM / Fernet) | No home-rolled primitives |
| LLM provider | **OpenAI** — model **`gpt-5.4-nano`** (swappable adapter) | Async client; model ID via `.env` |
| Document store | SQLite+SQLCipher *or* encrypted file store | Per-user key isolation |
| Session vault | Encrypted store, per-session key | <5ms/token lookup |
| KMS | **Mock KMS**, KMS-compatible interface | Envelope encryption design |
| Tests | **pytest + pytest-asyncio** | 5 mandated scenarios |
| Packaging / run | Docker, docker-compose, `.env` | `docker-compose up` / `python demo.py` |
| Observability | `rich` (Tier 1) · optional Streamlit (Tier 2) | See §6 |

---

## 3. System Architecture

```
                    TRUST BOUNDARY (YourAI infrastructure)
 ┌──────────────────────────────────────────────────────────────────────┐
 │  upload (PDF/DOCX/TXT)                                                  │
 │        ▼                                                                │
 │  [store]        Document Store — AES-256 at rest, per-USER key          │
 │        ▼  (fetch + decrypt + chunk)                                     │
 │  [detection]    Presidio → entity spans {type, confidence}              │
 │        ▼                                                                │
 │  [obfuscation]  engine selects strategy per type; writes token map      │
 │        │            ├─ tokenize  → [PHI_NAME_a3f2]                       │
 │        │            └─ pseudonymize → realistic surrogate               │
 │        ▼                                                                │
 │  [vault]        Session Vault — token↔original, per-SESSION key,         │
 │        │            deterministic in-session / random across sessions   │
 │        ▼                                                                │
 │  [pipeline]     assemble obfuscated context  ──pre-send 0-PII check──┐  │
 │                                                                      │  │
 │  [deobfuscation] vault lookup + token replacement (incl. inflected)  │  │
 │        ▲                                                              │  │
 │  [audit]        every event logged: ts, session, type, token, action │  │
 │        │            (NEVER raw values)                                │  │
 └────────┼──────────────────────────────────────────────────────────┼──┘
          │ restored answer → user                                     ▼
                                              External LLM (sees only obfuscated text)
```

### Component boundaries & interfaces (mandated layout)
*Per-component **responsibilities + acceptance live in PRD §7** and are not
repeated here. Below is the module map and the data each component hands off.*

- **`/store`** — in: file (PDF/DOCX/TXT) + user key → out: decrypted plaintext.
  (PRD §7.1)
- **`/detection`** — in: text → out: `list[EntitySpan{type, category,
  confidence, start, end}]`. (PRD §7.2)
- **`/obfuscation/strategies`** — `ObfuscationStrategy` base class; concretes
  `Tokenization`, `Pseudonymization`. New strategy = new subclass, zero harness
  change. (PRD §7.3)
- **`/obfuscation/engine`** — in: text + spans + session vault → out: obfuscated
  text; picks strategy per entity type; mints/looks-up tokens via the vault.
  (PRD §7.3)
- **`/vault`** — interface: `obfuscate(value, entity) -> token` (lookup-or-mint),
  `restore(token) -> value`, `destroy()`; per-session key; value→token +
  token→value indices. (PRD §7.4)
- **`/pipeline`** — orchestrates store→detect→obfuscate(context **and** query)
  →LLM→deobfuscate; owns the pre-send 0-PII guard; async throughout. (PRD §7.5)
- **`/deobfuscation`** — in: LLM text + vault → out: restored text (exact +
  inflected/attached; tokenless left untouched). (PRD §7.6)
- **`/audit`** — append-only sink; `log(event)` interface; token IDs only.
  (PRD §7.7)
- **`/observability`** *(additive)* — View A reads `/audit`; View B reads
  in-process state. (PRD §7.9, §6 above)
- **`/tests`** — unit + integration; the 5 mandated scenarios.

### Strategy-per-entity map (locked)
- **Tokenize:** `SSN`, `MRN`, `ACCOUNT_NUMBER`, `CASE_ID`, **`DIAGNOSIS`**.
- **Pseudonymize:** `NAME`, `DOB`, address, `EMAIL`, `PHONE`.
- **Token format:** `[CATEGORY_ENTITYTYPE_RANDOMID]` (CATEGORY ∈
  PII/PHI/LEGAL/FIN); `RANDOMID` is per-session random, never derived from the
  value; within-session consistency via the vault's value→token index (PRD
  §7.3/§7.4).
- Rationale in `docs/readme-draft.md` §3 / `docs/live-review-prep.md` Q3.

---

## 4. Two Encrypted Stores (don't conflate)

| | Document Store (`/store`) | Session Vault (`/vault`) |
|---|---|---|
| Holds | encrypted documents | token↔original mapping |
| Key scope | per **user** | per **session** |
| Lifecycle | persistent | purged on logout/expiry |
| Reversibility | user-key gated | irreversible once destroyed |

The brief overloads the word "vault"; we keep these named apart everywhere.

---

## 5. Trust Boundary & Data Flow Rules

1. Raw values exist **only inside the boundary** (store, vault, in-process state).
2. **Outbound to LLM:** obfuscated text only — **both document context *and* the
   user query** (a name in the query reuses its document token); a **pre-send
   check** verifies zero PII ("verifiable by inspection").
3. **Logs/audit:** token IDs + entity types only — **never raw values**.
4. **Restore:** happens inside the boundary, for the authenticated session only.
5. Low-confidence detections are **redacted entirely** (fail-safe), never passed.

---

## 6. Observability Console (additive demo aid)

Two views at two trust levels, **never merged**:
- **View A — audit timeline:** reads `/audit` only → token IDs/types/actions, no
  raw values. Safe to show anyone. (Tier 1 `rich`; optional Tier 2 Streamlit.)
- **View B — transformation inspector:** reads **live in-session state** (not
  logs) → original → detected spans → exact obfuscated payload (+ "0 PII"
  assertion) → restored output. Privileged/in-boundary; never persisted.

Constraint: the console must never become a vault backdoor and never write raw
values to any sink. (Full spec: PRD §7.9.)

---

## 7. Key Assumptions

- **Retrieval = fetch+decrypt+chunk a document**, not semantic/vector RAG (no
  vector DB). Matches the per-document benchmarks.
- **Sessions modeled in code** (login/logout as lifecycle calls), demonstrated by
  the demo script — no auth server.
- **Mock KMS** is acceptable; design stays KMS/HSM-compatible (envelope
  encryption: per-doc/-session DEK wrapped by a KMS key).
- **We author our own fixtures** (representative PII/PHI docs); no provided one.
- **Detection runs locally** for security (sending PII to a cloud/LLM detector
  would defeat the purpose); recall is the accepted residual limit.
- Single-deployment, per-user/per-session isolation — not multi-tenant infra.
- Performance budgets (PRD §10) assume in-process vault + local detection on
  typical dev hardware.

---

## 8. Open Architectural Decisions (see PRD §12)
- Vault **storage backend** (SQLCipher vs encrypted-file vs in-memory+encrypted).
  Per-session key *derivation* is decided (PRD §7.4); only the backend is open.
- OpenAI key source (`OPENAI_API_KEY`: provided test key vs own).
- Observability console tier (Tier 1 only vs 1+2).

*(Resolved since v0.1: co-reference / restoration scope → PRD §7.6 MVP rule;
per-session key derivation → PRD §7.4.)*
