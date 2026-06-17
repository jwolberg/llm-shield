# RAG-Shield — Secure Context Pipeline

A **reversible de-identification gateway** that sits between a sensitive document
store and an external LLM. It detects PII/PHI/legal/financial entities, obfuscates
them (tokenization + pseudonymization) behind a **session-scoped, encrypted,
reversible vault**, sends only obfuscated context **and** query to the model, then
restores the answer for the user — auditing every transformation. **Raw values
never cross the trust boundary in a reconstructable form.**

> **Positioning.** This is a *compliance-aligned prototype* of the core technical
> controls — secure AI **middleware**, not a RAG chatbot, and explicitly **not** a
> fully HIPAA/SOC 2/ABA-compliant production system. Scope is a focused
> prototype of the core technical controls.

```
upload → login → [ detect → obfuscate → 0-PII pre-send guard ] → LLM
                                                                   ↓
        user answer ← de-obfuscate ← (tokenized response) ────────┘
                         (every step audited; vault purged on logout)
```

> **▶ Run the end-to-end demo:** `python demo.py` (or `docker-compose up`) runs the
> full pipeline — detect → obfuscate → call LLM → restore — end-to-end on the
> bundled `clinic_legal_record.pdf` test document, **no API key required**. Setup
> and details in **[Quick start](#quick-start)**.

---

## Live demo & walkthrough


**▶ Live demo:** https://operator-console-fjfupp7nqq-uc.a.run.app/

A **self-supplied sandbox** — upload only throwaway data, **never real PII** (anyone
with the link can use it, and requests spend the demo's LLM budget). It opens on the
read-only audit view; click **✛ New Chat** for the privileged Operator Console.

**Operator Console** — ask a question about a stored document; it's de-identified
before anything leaves the boundary, then restored just for you:

![Operator Console](docs/screenshots/operator-composer.png)

**The exact 0-PII payload sent to the LLM** — SSN / MRN / account / case-ID become
opaque tokens; names and emails become realistic *pseudonyms* (synthetic, not the
real values). A fail-closed pre-send guard blocks the call if any raw identifier
survives:

![Obfuscated payload sent to the LLM](docs/screenshots/roundtrip-payload.png)

**The restored answer the user sees** — real identifiers re-inserted (the model
never saw them), clinical facts kept visible by policy, verified by a round-trip
check (0 mismatches):

![Restored answer](docs/screenshots/roundtrip-answer.png)

**Shareable audit (View A)** — every transformation logged as token ids + entity
types only; structurally no raw-value column:

![Audit timeline (View A)](docs/screenshots/audit-timeline.png)

**The pipeline, verified each run** — 0 PII in the payload, every reversible entity
restored:

![Pipeline flow](docs/screenshots/flow.png)

**Architecture overview** — middleware, not a chatbot:

![Architecture overview](docs/screenshots/architecture.png)

---

## Quick start

**Two independent ways to run the end-to-end demo — pick one (either/or):**

### Option A — `pip install` + `python demo.py` (local; needs Python 3.10+)

```bash
# 1. Install the package and its dependencies
pip install -e .

# 2. Download the spaCy model used by the detector
python -m spacy download en_core_web_sm

# 3. Run the end-to-end demo on the bundled fixture
python demo.py
```

### Option B — `docker-compose up` (reproducible; needs only Docker)

```bash
docker-compose up        # runs the demo, then serves the audit console at :8501
```

Both options run the **same** demo. `python demo.py` performs the full round-trip
— upload → login → query → restored answer → logout — on the bundled
`secure-context-pipeline/tests/fixtures/clinic_legal_record.pdf` fixture (PDF, so
it exercises text extraction) and prints: the original document, the **provably
0-PII payload sent to the LLM**, the restored answer, the audit trail (token ids +
types only), and the post-logout state.

**No API key is required:** with no `OPENAI_API_KEY` set, the demo uses an offline
mock LLM so it runs out of the box. To call a real model, copy `.env.example` to
`.env` and set `OPENAI_API_KEY` (model id is config-driven via `LLM_MODEL`).

Option B additionally runs `python demo.py` in a pinned environment and starts the
optional **Tier-2 ops console** at **http://localhost:8501** (refresh once the demo
run finishes writing the store). The console is a shareable, **0-PII** view with
six sections — architecture, source document, flow, audit timeline (View A), the
redacted document the LLM saw, and a round-trip verdict — read from the audit log
+ a 0-PII run manifest. The raw original↔restored side-by-side is **not** here;
it stays in the in-process View B (the CLI demo).

### Development & tests

One-time dev setup (the detector tests need the spaCy model, same as the demo):

```bash
pip install -e ".[dev]"                     # package + pytest, ruff, mypy
python -m spacy download en_core_web_sm      # required by the detector/perf/leakage tests
```

Run the suite and the linter from the **repo root** (pytest is configured in
`pyproject.toml`, so it finds the tests and sets the import path automatically):

```bash
# Tests — run ONE of these (same full suite; `-q` only changes the output):
pytest                                       # full suite — 208 tests
pytest -q                                    # ...or quiet output

# Lint — a separate step, not a test command; run as needed:
ruff check secure-context-pipeline demo.py
```

Useful subsets (each runs on its own — pick whichever you want to inspect):

```bash
pytest secure-context-pipeline/tests/test_mandated_scenarios.py -v   # the 5 mandated scenarios
pytest secure-context-pipeline/tests/test_leakage.py                 # 100-run zero-leakage harness
pytest secure-context-pipeline/tests/test_perf.py                    # the 4 performance benchmarks
pytest -k "vault or session"                                         # by keyword
```

> If `pytest`/`ruff` aren't on your PATH after install, use `python -m pytest` /
> `python -m ruff` (some venv setups don't expose the console scripts).

**Optional Tier-2 audit console — two ways to launch it (either/or):**
`docker-compose up` (Option B above already does this for you), **or** the manual,
no-Docker setup below. If you go manual, it is **two steps** (both required), run
from the repo root, with `AUDIT_LOG_PATH` set on *each*:

```bash
pip install -e ".[observability]"                       # adds streamlit

# 1. Populate the store. The env var is REQUIRED — it tells the demo to write
#    audit.jsonl + run_manifest.json (plain `python demo.py` writes nothing).
AUDIT_LOG_PATH=audit.jsonl python demo.py

# 2. Serve the console at http://localhost:8501. Same env var so it reads the
#    files step 1 just wrote (the manifest path derives from AUDIT_LOG_PATH).
AUDIT_LOG_PATH=audit.jsonl streamlit run \
  secure-context-pipeline/observability/streamlit_app.py
```

If the console shows **"No run manifest found,"** you went the manual route but
skipped step 1, or started streamlit without `AUDIT_LOG_PATH`.

There are **two distinct Streamlit consoles** — choose by what you want to see.
The one above is the shareable, 0-PII **audit console**. The other is the
**operator console (interactive — upload your own document):** a separate,
**privileged** console where you upload a PDF/DOCX/TXT (encrypted at rest,
per-user key — challenge R1), pick it from a dropdown of stored documents, and
run obfuscation on it. It's in-boundary (it may show raw values) — deliberately
*not* the shareable audit console above. No env vars needed:

```bash
pip install -e ".[observability]"            # adds streamlit
streamlit run secure-context-pipeline/observability/operator_app.py
```

---

## 1. Threat model — what attacks does the design resist?

The central claim: *contractual zero-retention is not a control; the technical
guarantee is that raw PII/PHI/privileged content never crosses the trust boundary
in a reconstructable form.*

| Attack | Resisted | How |
|---|---|---|
| **Provider data exposure** (LLM/intermediary reads raw PII) | ✅ | Only obfuscated context + query leave the boundary; tokens are meaningless without the vault |
| **Network interception** of the outbound call | ✅ | No recognizable raw value in transit — a **fail-closed pre-send guard** blocks the request if any obfuscated value survives — over TLS |
| **Vault compromise across sessions** | ✅ | Per-session encryption key; Session A's vault is cryptographically inaccessible to Session B |
| **Cross-session linkage / frequency analysis** | ✅ | Tokens are random (CSPRNG) and non-deterministic across sessions; mappings are destroyed on logout |
| **Log / audit leakage** | ✅ | The audit log is structurally incapable of holding a raw value (`AuditEvent` has no value field); it records token ids + entity types only |
| **Re-identification of high-risk identifiers** | ✅ | SSN / MRN / ACCOUNT_NUMBER / CASE_ID are tokenized (opaque), never pseudonymized |
| **Data at rest** in the document store | ✅ | AES-256-GCM with per-user envelope encryption via a (mock) KMS; retrievable only by the owning user |
| **Detection gap** (an undetected entity passes through) | ⚠️ partial | Layered detectors + redact-on-low-confidence; **NER recall is the residual limit** (see Known gaps) |
| **Within-session inference** on pseudonymized quasi-identifiers | ⚠️ partial | Documented; mitigations (generalization / k-anonymity) are next-day work |

The fail-safe principle runs throughout: a low-confidence detection is **redacted
entirely** rather than risk passing through, and an unresolved token in a response
is scrubbed rather than shown to the user.

---

## 2. Entity detection approach and why

**Microsoft Presidio** (spaCy NER + pattern recognizers + custom recognizers,
with confidence scores), using the lightweight `en_core_web_sm` model.

Why Presidio — and it is partly a *security* argument:

- **Runs locally, inside the boundary.** Cloud detection (e.g. AWS Comprehend) or
  LLM-based detection would **send the very PII we are protecting to a third
  party** — self-defeating. Local NER keeps detection in-boundary.
- **Hybrid accuracy.** Pattern/regex recognizers nail structured identifiers
  (SSN, MRN, account/case ids); spaCy NER catches free-text `NAME`. Custom
  recognizers cover the domain catalog. Confidence scores drive the
  redact-on-low-confidence fail-safe.
- **Extensibility for free.** Adding an entity type is a config/recognizer change
  — **zero changes to the obfuscation engine or vault**.

The detector reliably covers the full **required-minimum** catalog (NAME, SSN,
DOB, EMAIL, PHONE, MRN, DIAGNOSIS, ACCOUNT_NUMBER, CASE_ID), plus MEDICATION,
TAX_ID, INSURANCE_ID. **Tradeoff:** local NER is CPU-bound (a scaling
consideration), and recall on novel/free-text formats is the known limit.

---

## 3. Tokenization vs. pseudonymization

The detector emits an entity; a config-driven strategy map decides how to
obfuscate it. Both strategies sit behind one base class and are swappable via
config with no business-logic change.

| Entity | Strategy | Reasoning | Tradeoff accepted |
|---|---|---|---|
| **`NAME`** | **Pseudonymize** → realistic fake name | The LLM needs a plausible referent to reason about people and relationships; a fake name preserves the grammatical and semantic role | Within-session inference risk on rare names (mitigated by cross-session non-determinism) |
| **`SSN`** | **Tokenize** → `[PII_SSN_a3f2]` | A pure identifier with no semantic value to the model; a fake SSN adds zero reasoning benefit and only re-identification risk | The model cannot "see" the number — but it never needs to |
| **`DIAGNOSIS`** (and `MEDICATION`, `LAB_RESULT`) | **Visible** (default) | A clinical fact is not among HIPAA's 18 Safe Harbor identifiers; once identity is removed it is de-identified, so keeping it visible lets the model reason while adding ~zero re-id risk. Pseudonymizing it would assert a *wrong* condition (clinically unsafe) | Configurable: a deployment can tokenize ultra-rare or heightened-protection diagnoses (see policy note) |

**Principle:** *keep de-identified facts visible; pseudonymize when the entity's
realistic shape aids LLM reasoning and re-id risk is tolerable; tokenize when the
value is a pure identifier.* Tokens are deterministic within a session (same value
→ same token) and non-deterministic across sessions; pseudonyms preserve
entity-type semantics (a fake name stays a plausible name).

**De-identification policy (clinical facts visible).** Per HIPAA Safe Harbor
(45 CFR §164.514(b)), the 18 identifiers — names, dates, MRN, SSN, address,
contact, account/case ids — are what make a record PHI; **diagnoses, medications,
and lab results are not on that list**. RAG-Shield therefore leaves those clinical
facts *visible* by default (so the model can reason) while obfuscating every
identifier. Caveats, configurable per type: a *rare* condition plus age/region can
still re-identify (Safe Harbor's "no actual knowledge" clause), and substance-use
(42 CFR Part 2) / HIV / behavioral-health records carry heightened protection — a
cautious deployment can tokenize those. Identifiers embedded in clinical narrative
are still detected and removed.

---

## 4. Known gaps

- **Detection recall.** Undetected entities are silent leaks; the audit proves we
  obfuscated *detected* entities, not that we detected *everything*. Recognizers
  cover `NAME` (incl. all-caps `LAST, FIRST`), `ADDRESS` (street), `DOB`
  (context-gated, so a non-birth date isn't mis-aged), `EMAIL`, `PHONE`, `SSN`,
  `MRN` (incl. dashed/alphanumeric), `DIAGNOSIS`/`MEDICATION` (deny-list),
  `LAB_RESULT` (value+unit / named-test), `SETTLEMENT_TERMS`/`TRANSACTION`
  (monetary amounts, context-gated), `CASE_ID`, `ACCOUNT_NUMBER`, `TAX_ID`,
  `INSURANCE_ID`. Still **not** detected: free-text `CASE_STRATEGY` and
  non-monetary settlement terms ("dismiss all claims"), and lab grids with no
  unit/test name; `CLIENT_IDENTITY` overlaps `NAME`. Non-standard provider ids
  (NPI, CLIA, accession, license) are out of the regulatory catalog — flagged at
  low confidence and redacted by the fail-safe, but not specifically recognized.
- **Inflection / possessive at detection time.** `Margaret Chen's` in a query is a
  different detected string than `Margaret Chen` in the document, so it mints a
  separate surrogate and the LLM can't link them. No leak, and restore is still
  correct; a fix needs entity-value normalization.
- **Partial-pseudonym restoration.** If the model echoes only part of a pseudonym
  (a first name), it isn't restored; very short surrogates could in theory collide
  with unrelated substrings.
- **Within-session inference** on pseudonymized quasi-identifiers is not mitigated
  (no generalization / k-anonymity yet).
- **Mock KMS.** KMS-compatible envelope design, but not a real HSM/KMS; no key
  rotation.
- **Audit completeness.** No tamper-evidence / outbound-payload digest yet.
- **No authn/authz or HTTP API.** Sessions are modeled in code for the demo.
- **Model id unverified.** The configured `gpt-5.4-nano` is config-driven (`.env`)
  so a wrong id is a one-line fix; tests/CI never need a live key.

---

## 5. What I'd build next with an additional day

- Real **KMS/HSM** integration + key rotation + short-TTL ephemeral vault store.
- **Tamper-evident audit** (hash-chained / signed) + a logged outbound-payload
  digest — closes the "prove zero-leakage to an auditor" gap.
- **Recall evaluation harness** on a labeled PII/PHI dataset to *quantify* the
  detection gap instead of hand-waving it.
- **Entity-value normalization** (possessives, inflections, co-reference) so token
  reuse survives grammatical variation.
- **Quasi-identifier generalization / k-anonymity** to blunt within-session
  inference on pseudonyms.
- Detection as a **process-pool / worker service** for large documents (the
  CPU-bound scaling story), and an HTTP API with real authentication.
- A **read-only observability console** (audit timeline + transformation
  inspector) that never decrypts a vault outside its session.

---

## Architecture

Package layout under `secure-context-pipeline/`:

| Module | Responsibility |
|---|---|
| `store/` | Secure document store — text extraction (TXT/PDF/DOCX) + AES-256-GCM at rest via per-user KMS envelope |
| `detection/` | Presidio detector + custom recognizers; config-driven entity catalog |
| `obfuscation/` | Strategies (`tokenization`, `pseudonymization`) + engine (detect → strategy → vault → text, with redact fail-safe) |
| `vault/` | Session-scoped, encrypted, reversible surrogate↔value vault |
| `pipeline/` | LLM adapter, session lifecycle, pre-send 0-PII guard, and the `SecurePipeline` orchestrator |
| `deobfuscation/` | Restores tokens + pseudonyms in the response; scrubs unknown tokens |
| `audit/` | Append-only, queryable audit log (token ids + types only); JSONL sink for the ops console |
| `observability/` | View A — `rich` audit timeline + shareable Streamlit console (six 0-PII sections, over the audit log + run manifest); View B — in-process transformation inspector (privileged, raw, never persisted) |
| `core/` | Shared domain models + structural protocols |

**Tech stack:** Python 3.10+, `asyncio`, `cryptography` (AES-256-GCM / Fernet),
Presidio + spaCy, OpenAI async SDK (provider behind an adapter), `faker`,
`pytest` + `pytest-asyncio`.

---

## License

Released under the [MIT License](LICENSE).

> **Note:** This is a prototype demonstrating security controls, not a
> production-certified compliance system. The bundled fixtures contain only
> synthetic data — never upload real PII/PHI.
