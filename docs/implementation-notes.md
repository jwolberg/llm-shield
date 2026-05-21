# Implementation Notes

Running log of decisions made during implementation that weren't fully specified
in the docs, deviations, and tradeoffs. Newest first.

## Phase 0 — Foundations (2026-05-21)

- **No `docs/spec.md`.** The `implement` skill lists it as required; this project
  uses `docs/PRD.md` + `docs/challenge.md` + `docs/BUILD_PLAN.md` instead (the
  plan/implement authority order). Proceeded on those.
- **Added a non-mandated `core/` package** for shared domain models + protocols.
  All mandated dirs still exist; `core/` just avoids duplicating types across
  modules and prevents circular imports. (Deviation from the strict layout, but
  additive.)
- **Hyphenated `secure-context-pipeline/` isn't an importable Python name.**
  Treated it as a *source root*: subpackages (`core`, `store`, …) are importable
  as top-level names via pytest `pythonpath` + setuptools `packages.find where`.
  All intra-project imports are absolute (`from core.models import ...`).
- **Detection stays synchronous; only vault/store/LLM/audit protocols are async.**
  Detection is CPU-bound — faking async would be misleading. The pipeline will
  offload it to an executor (relevant to live-review Q1). Documented on
  `DetectorProtocol`.
- **Token type defines format only** (`render()` + `TOKEN_RE`). Minting,
  collision-checking, and parsing are deferred to the vault (P1) and
  de-obfuscation (P2) — kept logic out of P0 per scope.
- **Extended-entity strategy assignments** (beyond the entities PRD §7.3 mapped
  explicitly): `CLIENT_IDENTITY` → pseudonymize (it's a name); `MEDICATION`,
  `INSURANCE_ID`, `LAB_RESULT`, `SETTLEMENT_TERMS`, `CASE_STRATEGY`, `TAX_ID`,
  `TRANSACTION` → tokenize. Same principle as the locked map (pseudonymize names,
  tokenize identifiers / high-re-id-risk values). Flagged for review.
- **Dependencies declared minimally** (`python-dotenv` only). Heavy runtime deps
  (presidio, spacy, openai, cryptography, faker, pdf/docx) are added in the
  tickets that introduce them — keeps installs light and per-ticket honest.
- **`EntitySpan` carries the raw `value`** (matched substring). It lives only
  in-process inside the trust boundary and is never logged/serialized;
  `AuditEvent` has no raw-value field by construction (PRD §7.7).
- **`gpt-5.4-nano` is the configured model default** but is unverifiable against
  Jan-2026 knowledge — kept config-driven (`.env`) so a wrong ID is a one-line fix.
