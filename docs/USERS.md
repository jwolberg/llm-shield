# Users

Who RAG-Shield is for, and what each of them needs from it. This expands on
**PRD §5 (Target Users)** and grounds each persona in what the system actually
does: a per-user encrypted document store, a session-scoped reversible vault,
detect→obfuscate→pre-send-guard→LLM→de-obfuscate, and an audit log that records
token ids + entity types only — never raw values.

There are two macro-groups:

- **Domain professionals** who bring sensitive documents into an external LLM and
  need a *correct, restored* answer — without the raw data ever leaving the trust
  boundary. (Physician, Attorney, Financial Advisor.)
- **Governance & assurance** roles who must *trust and verify* that the controls
  hold. (Compliance Officer, Security/Compliance Reviewer.)

| Persona | Primary interface | Happy when… |
|---|---|---|
| Physician | Pipeline / app (query flow) | The answer about *their* patient is correct and reads naturally — and PHI never left the building |
| Attorney | Pipeline / app (query flow) | Privileged client/matter detail is usable by the model yet provably never transmitted |
| Financial advisor | Pipeline / app (query flow) | Account/tax identifiers are protected while the model still reasons about the portfolio |
| Compliance officer | Config + audit query | Policy (what's sensitive, which strategy) is enforced by config, and they can answer "what is protected?" |
| Security/compliance reviewer | **View A — audit timeline (read-only)** | They can *prove*, from logs alone, that no raw value crossed the boundary |

---

## Domain professionals

These three share one interaction shape — *upload a sensitive document, ask a
question, get a restored answer* — and differ mainly in the entity categories
they care about. Each owns their documents under a **per-user key** (Document
Store); their session gets its **own vault**, purged on logout.

### Physician (PHI)

- **Who they are:** A clinician who wants to use an external LLM to summarize or
  reason over patient records, discharge notes, or lab results.
- **How they use it:** Upload a record (PDF/DOCX/TXT) → log in → ask a clinical
  question that may itself name the patient ("What is Margaret Chen's diagnosis
  and current medication?") → read the restored answer.
- **What they need to see:** The real answer with real names/values restored, in
  fluent prose. They should *not* see tokens. They never need to see the
  obfuscated payload — but should be able to trust it existed.
- **Interface:** The query pipeline (today: `demo.py` / programmatic; future: an
  authenticated app or API). Clinical-grade latency matters (PRD <15s round-trip).
- **What makes them happy:** Correct, natural answers about the right patient,
  with zero workflow friction — and the confidence that PHI never reached the
  model. DIAGNOSIS is *tokenized* (not pseudonymized) so the model can't reason
  about the wrong condition.

### Attorney (Legal privilege)

- **Who they are:** A lawyer handling privileged client/matter material — client
  identity, case strategy, settlement terms.
- **How they use it:** Upload a matter file → ask about the matter, often
  referencing the client by name → get a restored, privilege-safe answer.
- **What they need to see:** A usable answer where the client name is restored;
  assurance that client identity and strategy were never transmitted (the
  attorney-client / work-product line held).
- **Interface:** The query pipeline / app. Same token-consistency need as the
  physician — the client named in the *query* must map to the *same* surrogate as
  in the document so the model treats them as one entity.
- **What makes them happy:** The model reasons about "the client" coherently
  (pseudonymized name) while CASE_ID / SETTLEMENT_TERMS stay opaque tokens, and
  nothing privileged ever leaves the boundary.

### Financial advisor (Financial)

- **Who they are:** An advisor or banker reasoning over statements, holdings, or
  tax documents.
- **How they use it:** Upload a financial document → ask portfolio/tax questions →
  get a restored answer.
- **What they need to see:** Real figures and account context restored in the
  answer; assurance that account numbers and tax ids never went out.
- **Interface:** The query pipeline / app.
- **What makes them happy:** The model reasons usefully about the portfolio while
  ACCOUNT_NUMBER / TAX_ID are tokenized identifiers with no re-identification risk.

---

## Governance & assurance

### Compliance officer

- **Who they are:** The internal owner of "what counts as sensitive and how we
  handle it" — sets and maintains policy across the organization.
- **How they use it:** Tunes the **entity catalog** and the **strategy map**
  (tokenize vs. pseudonymize per type) and the **confidence threshold** — all
  config, no code. Periodically queries the audit log to confirm coverage and
  spot-check behavior.
- **What they need to see:** Which entity types are protected and by which
  strategy; how often low-confidence detections are redacted; aggregate audit
  activity by entity type — never raw values.
- **Interface:** Configuration (`detection/config.py`, `obfuscation/config.py`,
  settings) plus **audit queries** (filter by event/type/session). A summary/
  reporting layer over the audit log would serve them well.
- **What makes them happy:** Policy is enforced declaratively and is easy to
  change ("add `PASSPORT_NUMBER`" = one config edit); they can state, with
  evidence, exactly what the system protects and how.

### Security / compliance reviewer

- **Who they are:** The independent verifier — internal audit, an external
  assessor, or an incident responder — who must *prove* that no sensitive data was
  transmitted to the LLM. This is the persona PRD §5 calls out explicitly.
- **How they use it:** After the fact, reconstructs what happened in a session
  from the **audit log alone**: which entities were detected, that they were
  obfuscated, that only tokens were injected to the LLM, that tokens were
  restored on the way back, and that the vault was destroyed on logout.
- **What they need to see:** A clear, chronological timeline of audit events —
  `ENTITY_DETECTED → ENTITY_OBFUSCATED → TOKEN_INJECTED_TO_LLM_CONTEXT →
  TOKEN_RESTORED → VAULT_DESTROYED` — showing **token ids + entity types +
  direction only**. Crucially, they must be able to confirm the absence of any
  raw value. They must **never** be able to read or reverse a vault (the view is
  not a backdoor).
- **Interface:** **View A — a read-only audit timeline** (the planned `rich`
  console over the `/audit` store; a Streamlit read-only view is the optional
  Tier-2). It reads the audit log and nothing else.
- **What makes them happy:** They can answer "prove no PII was sent" using only
  the logs, with no access to raw data and no way to de-obfuscate. The audit's
  structural guarantee — `AuditEvent` has no raw-value field — is what lets them
  trust it.

---

## How this maps to interfaces

The brief's non-goals exclude a production UI/API, so today the professional flow
runs through `demo.py` / the `SecurePipeline` API. The two observability surfaces
in the plan exist to serve the governance personas without weakening the trust
boundary:

- **View A — audit timeline (reviewer):** read-only over the audit log; proves the
  security story; never touches a vault. *(Phase 5 P5-T1.)*
- **View B — transformation inspector (engineering/demo):** shows original →
  detected spans → obfuscated payload (with the "0-PII" assertion) → restored
  output, **in-process**, never from logs and never persisted. Useful for
  building trust during a demo; it is explicitly *not* a vault backdoor.
  *(Phase 5 P5-T2.)*

The separation is deliberate: the reviewer's view reads only token ids and types,
while the inspector's richer view lives in-process and is never written anywhere —
so neither surface becomes a way to recover raw values outside an active session.
