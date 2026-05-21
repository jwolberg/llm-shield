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

## Phase 1 — Offline core (2026-05-21)

- **P1-T3 built ahead of P1-T2.** P1-T3's real dependencies are P0-T2 + P1-T1
  only (the strategies just generate surrogates; they don't need a detector), so
  it was implemented before P1-T2 (Detection). The dependency-order *list* shows
  P1-T2 first, but per-ticket deps allow this. P1-T4 (engine) still needs both.
- **Tokenization `rid` = 2 random bytes (4 hex chars) by default.** Configurable
  via `rid_bytes`. The strategy does **not** guarantee uniqueness — collision
  checking on mint is the vault's job per the base-class contract (P1-T1), so a
  short rid is fine and keeps tokens readable in the demo.
- **Pseudonymization fallback = `faker.word()`** for any entity_type without an
  explicit generator. In practice every entity mapped to `PSEUDONYMIZE`
  (NAME, DOB, ADDRESS, EMAIL, PHONE, CLIENT_IDENTITY) has a generator; unmapped
  types tokenize. The fallback is defensive only, never reached in normal flow.
- **`faker>=24.0` added** as the pseudonymization surrogate source (first runtime
  dep beyond cryptography/dotenv; per the "add deps in the ticket that needs
  them" rule).
