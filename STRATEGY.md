---
name: RAG-Shield
last_updated: 2026-05-22
---

# RAG-Shield Strategy

## Target problem

Professionals with the most sensitive data — physicians, attorneys, financial advisors — can't safely use external LLMs on it. Manual redaction kills the answer's usefulness; sending it raw exposes PII/PHI/privilege to a third party, and contractual no-retention promises aren't a control you can prove. The hard part is removing every identifier while preserving the context the model needs to reason, then restoring it so the answer is actually usable.

## Our approach

External LLMs should only receive context that is **useful for reasoning but useless for re-identification** — so the trust boundary is enforced by what we send, not by trusting the provider. Re-identification is confined to a live, session-scoped vault that is destroyed on logout: reversible within a session, irreversible across them.

## Who it's for

**Primary:** Security / compliance reviewer — they're hiring RAG-Shield to *prove, from the audit log alone (token ids + entity types, never raw values), that no PII/PHI/privilege ever crossed the boundary*. Chosen as the anchor because their job stresses the product's central guarantee hardest. (In a real deployment they prove the story; the professionals generate the sessions.)

**Secondary:** Domain professionals (physician, attorney, financial advisor) — the value generators, hiring it to *get a correct, restored answer from an external LLM on a sensitive document without the raw data leaving the boundary*. Compliance officer — *sets policy (entity catalog, strategy map, confidence threshold) by config, not code*.

## Key metrics

- **Zero-PII leakage rate** — % of outbound LLM payloads with zero recognizable raw PII/PHI/privilege; target 100% across ≥100 automated runs on varied fixtures. Measured by the pre-send guard + leakage test suite. **Bounded by detector recall:** the vault-backed guard and its independent re-detection backstop can only stop values the detector recognizes — an entity the detector never finds is not caught. Recall is therefore a security control, not a best-effort feature.
- **Restore correctness** — % of token references in LLM responses restored to originals, with zero tokens leaking to the user; target 100%. Measured by de-obfuscation integration tests. **Known gap:** exact tokens, pseudonyms, and attached forms (`[TOKEN]'s`) are restored; true morphological inflection and co-reference ("the patient") are not yet handled.
- **Performance envelope** — round-trip <15s and obfuscation-only <2s for a 2,000-word doc; vault lookup <5ms per token; <500ms to restore a 500-token response. Measured by the benchmark harness.
- **Graceful degradation rate** — low-confidence entities redacted entirely, never passed through unmasked; target 100% (no unmasked passthrough). Measured by detector + degradation tests.
- **Audit completeness & cleanliness** — every obfuscation/de-obfuscation event logged (timestamp, session, entity type, token, action) with zero raw values present; target 100% / 0 raw values. Measured by audit-log assertion tests. *(This is the metric the primary persona reads.)*

## Tracks

### Detection & classification coverage

Find and classify every sensitive entity across the four data categories, with confidence scoring and graceful degradation. (`detection/`)

_Why it serves the approach:_ you can't make a value useless for re-identification if you don't first find it.

### Obfuscation strategy

The principled, config-swappable selection per entity type: keep visible, pseudonymize, or tokenize. (`obfuscation/`)

_Why it serves the approach:_ this is the "useful for reasoning, useless for re-identification" tradeoff made concrete — keep de-identified clinical facts (diagnosis/medication/lab) visible since they aren't HIPAA Safe Harbor identifiers, pseudonymize so the model can reason about "a person," and tokenize identifiers that carry no reasoning value.

### Vault & reversibility

Session-scoped, encrypted, bidirectional token↔original mapping — deterministic within a session, irreversible across — purged on logout, over a per-user encrypted store. (`vault/`, `deobfuscation/`, `store/`)

_Why it serves the approach:_ it's the return-trip guarantee that makes "irreversible across sessions" true and lets users get a restored answer safely.

### Provable assurance

The pre-send 0-PII guard, the clean audit log, and the read-only reviewer view. (`audit/`, pipeline guard, View A)

_Why it serves the approach:_ it's how the boundary is *proven* from logs alone — the thing the primary persona is hired to do.

## Not working on

- RAG semantic/vector retrieval — no vector DB, no embeddings. This is secure AI **middleware**, not a RAG chatbot.
- A user-facing application UI or production HTTP API. Exception: the lightweight read-only ops console, kept as a demo aid that makes the security properties visible.
- Hosting or fine-tuning LLMs.
- Production KMS, HA, multi-region — the design must be *compatible*, not built.
- Full HIPAA / SOC 2 / ABA production compliance — this is a compliance-*aligned* prototype of the core controls, bounded to an 8–10h budget.

## Marketing

**One-liner:** A reversible de-identification gateway between your sensitive documents and any external LLM — raw values never cross the trust boundary in a reconstructable form.

**Key message:** Don't trust the provider's promises; enforce the boundary technically. RAG-Shield sends the model only what's useful for reasoning and useless for re-identification, then restores the answer — and proves, from the audit log alone, that nothing sensitive ever left.
