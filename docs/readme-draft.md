# README Content Tracker

**Status:** Living draft — assembled into the final `README.md` (at the
`secure-context-pipeline` root) before submission.
**Required sections (from `docs/challenge.md`):** the 5 below are mandatory.
**Legend:** ✅ locked · ✍️ drafted, refine after build · ❓ pending · ⬜ stub

> Final README must *also* include a working setup guide (`docker-compose up` or
> `pip install + python demo.py`) per submission instructions — tracked at the
> bottom. The 5 sections below are the graded content.

---

> **Positioning (lead the README with this):** a *compliance-aligned secure
> context pipeline **prototype*** that demonstrates the core technical controls
> — secure AI **middleware**, not a RAG chatbot, and explicitly **not** a fully
> HIPAA/SOC 2/ABA-compliant production system.

## 1. Threat model — what attacks does the design resist? ✍️

| Attack | Resisted? | How |
|---|---|---|
| **Provider data exposure** (LLM/intermediary reads raw PII) | ✅ | Only obfuscated context leaves the boundary; tokens are meaningless without the vault |
| **Network interception** of outbound LLM call | ✅ | No recognizable PII in transit (pre-send zero-PII audit check) + TLS |
| **Vault compromise — cross-session** | ✅ | Per-session key; Session A vault cryptographically inaccessible to Session B |
| **Cross-session linkage / frequency analysis** | ✅ | Non-deterministic tokens across sessions (see live-review Q6) |
| **Log/audit leakage** | ✅ | Logs carry token IDs + entity types only — never raw values (hard requirement) |
| **Re-identification of high-risk identifiers** | ✅ (mitigated) | SSN/MRN/ACCOUNT_NUMBER/CASE_ID/DIAGNOSIS tokenized (opaque), not pseudonymized |
| **Detection gap** (undetected entity passes through) | ⚠️ partial | Layered detectors + redact-on-low-confidence; **recall is the residual limit** |
| **Within-session inference** on quasi-identifiers (pseudonyms) | ⚠️ partial | Documented; mitigations are next-day work (k-anonymity/generalization) |
| **Vault-as-backdoor** (e.g. via ops console) | ✅ | Console never decrypts a vault outside its session; View A reads logs only |

Anchor sentence: *"Contractual zero-retention is not a control; the technical
guarantee is that raw PII/PHI/privileged content never crosses the trust
boundary in a reconstructable form."*

---

## 2. Entity detection approach & why ✍️

- **Choice: Microsoft Presidio** (spaCy NER + pattern recognizers + custom
  recognizers, with confidence scores and config-driven custom entities).
- **Why — and it's partly a *security* argument:**
  - **Runs locally / in-boundary.** Cloud detection (AWS Comprehend) or
    LLM-based detection would **send the very PII we're protecting to a third
    party** — self-defeating. Local NER keeps detection inside the trust
    boundary.
  - **Extensibility for free:** adding `PASSPORT_NUMBER` is a recognizer-config
    change — zero changes to obfuscation/vault (meets the hard NFR).
  - **Hybrid accuracy:** rules nail structured IDs (SSN/MRN/account); NER catches
    free-text `NAME`/`DIAGNOSIS`. Confidence scores feed redact-on-low-confidence.
- **Tradeoff (state it):** accuracy vs. latency vs. cost — local NER is CPU-bound
  (drives the Q1 scaling story); recall on novel formats is the known limit.

---

## 3. Tokenization vs. pseudonymization — comparison (≥2 entity types) ✍️

| Entity | Strategy | Reasoning | Tradeoff accepted |
|---|---|---|---|
| **`NAME`** | **Pseudonymize** → realistic fake name | LLM needs a plausible referent to reason about people/relationships; a fake name preserves grammatical + semantic role | Within-session inference risk on rare names (mitigated by cross-session non-determinism) |
| **`SSN`** | **Tokenize** → `[PII_SSN_a3f2]` | No semantic value to the model; a realistic fake SSN adds zero reasoning benefit and only re-id risk | Model can't "see" the number — but it never needs to |
| **`DIAGNOSIS`** (3rd, the interesting one) | **Tokenize** | Pseudonymizing to a *different real* diagnosis would make the model reason about the **wrong condition** (clinically wrong); pseudonymized PHI is also high re-id risk | Reduced clinical-reasoning fidelity — accepted for safety/correctness |

Principle: **pseudonymize when the entity's realistic shape aids LLM reasoning
and re-id risk is tolerable; tokenize when the value is a pure identifier or the
re-id/correctness risk outweighs the reasoning benefit.**

---

## 4. Known gaps ✍️

- **Detection recall** — undetected entities are silent leaks; the audit log
  proves we obfuscated *detected* entities, not that we detected *everything*
  (live-review Q5).
- **True co-reference** — indirect references with no token aren't restored
  (fidelity gap, not a leak; live-review Q2).
- **Within-session inference** on pseudonymized quasi-identifiers (live-review Q3).
- **Mock KMS** — KMS-compatible by design, but not a real HSM/KMS.
- **Audit completeness** — no payload digest / tamper-evidence yet.
- **No authn/authz or HTTP API** — sessions modeled in code for the demo.
- **Obfuscate-before-embed not exercised** — we fetch+decrypt+chunk (no
  embeddings). If RAG is added later, embeddings must come from *obfuscated* text
  or a *local* model — never by sending raw text to an external embedder.
- *(Append build-time discoveries here.)*

---

## 5. What I'd build next with an additional day ✍️

- Real **KMS/HSM** integration + key rotation + short-TTL ephemeral vault store.
- **Tamper-evident audit** (hash-chained/signed) + logged outbound-payload digest
  → closes the HIPAA-proof gap (Q5).
- **Recall evaluation harness** on a labeled PHI/PII dataset → quantify the
  detection gap instead of hand-waving it.
- **Quasi-identifier generalization / k-anonymity** to blunt within-session
  inference (Q3).
- Detection as a **process-pool/worker service** for large docs (Q1 scaling).
- Better **co-reference handling** on the response (Q2).
- Harden the Tier-2 **Streamlit ops console**; add an HTTP API + real auth.

---

## Setup guide (mandatory, assemble last) ⬜
- [ ] `docker-compose up` path
- [ ] `pip install -r requirements.txt && python demo.py` path
- [ ] Where the bundled fixture doc lives + what the demo shows
- [ ] `.env` / required env vars (LLM key, etc.)
