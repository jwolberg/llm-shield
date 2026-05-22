# Feature Spec

## Feature Request
- Original request: Add a third obfuscation strategy, **`GENERALIZE`** (open issue
  #1 in `docs/USE-CASES.md`), alongside Tokenization and Pseudonymization. Goal:
  *hide identity, preserve meaning* — replace an identity-bearing **attribute**
  with a generalized descriptor that keeps reasoning context for the LLM, instead
  of an opaque token or a wrong fake value. MVP scope: `DOB → age`
  ("a 54-year-old") and `ADDRESS → region` ("a residential address in Illinois").
  Amount/transaction ranging is a noted follow-up.

## Problem Statement
- **What:** today `DOB` is *pseudonymized* to a **random** fake date (so the age
  the LLM could reason about is wrong/lost), and identifiers are tokenized
  (opaque). Neither preserves the *magnitude/age/region* context that makes the
  LLM's answer useful. `[REDACTED]`/random-date both throw away meaning.
- **Who:** the professional users (physician/advisor) whose tasks need "a
  ~50-something patient" or "a high-net-worth client in Illinois", not the exact
  DOB/address — and not a misleading fake one.
- **Why:** it's the core product promise (PRD §1): obfuscated context must "retain
  enough semantic structure for the model to reason correctly."

## Target User and Workflow
- **Primary user:** physician / financial advisor doing summarization or
  risk-review where age/region/magnitude matters but exact identity must not leave.
- **Current workflow:** `DOB 03/14/1979 → <random fake date>`; the LLM sees a
  plausible but **wrong** age. `ADDRESS → <random fake address>`.
- **Desired workflow:** `DOB 03/14/1979 → "a 46-year-old"`; `2842 N. Broadway St,
  Chicago, IL → "a residential address in Illinois"`. The LLM reasons over the
  generalized fact; no raw value leaves the boundary.

## Success Condition
- A new `GENERALIZE` strategy turns `DOB`/`ADDRESS` into a generalized,
  **0-PII** descriptor (containing no part of the raw value), selected via the
  config strategy map, with the round-trip behavior correct and documented.

## Scope

### In scope
- **`Strategy.GENERALIZE`** enum value (`core/models.py`).
- **`Generalization` strategy** (`obfuscation/strategies/generalization.py`)
  implementing `ObfuscationStrategy.generate`:
  - `DOB` → `"a {age}-year-old"` (parse ISO `YYYY-MM-DD`, `MM/DD/YYYY`,
    `Month D, YYYY`; age from the current date). If unparseable → a safe generic
    `"an individual"` (never echo the raw date).
  - `ADDRESS` → `"a residential address in {region}"` where region is a US state
    name/abbreviation found in the value; else `"a residential address"`.
- **Engine support**: `GENERALIZE` is a **non-vaulted, one-way** path (like
  `REDACT`) — the engine computes the descriptor and does **not** call
  `vault.obfuscate` (no token, no restore entry).
- **Strategy map** (`obfuscation/config.py`): `DOB → GENERALIZE`,
  `ADDRESS → GENERALIZE`.
- **Round-trip verdict update** (the ripple, see below).
- Tests + docs.

### Out of scope
- **Reversible generalization** (Option B, "hybrid token + descriptor") — noted as
  a follow-up; MVP is one-way.
- Amount/`TRANSACTION` ranging, number parsing, currency detection.
- Age **banding** ("in their 50s") — MVP uses exact age; banding is a follow-up
  privacy-tightening toggle.
- Locale beyond US states.

## Constraints

### Decision — reversibility (resolved): **Option A, one-way.**
A generalized descriptor (`"a 46-year-old"`) is **lossy** (can't reconstruct the
DOB) and **not unique** (many people are 46), so it cannot be a vault key. MVP:
the descriptor is **not vaulted and not restored** — it stands in the user-facing
answer as-is (the user reads "a 46-year-old", which is correct and sufficient).
Option B (emit a restorable token *and* a descriptor) is recorded as a follow-up.

### Consequence — round-trip is intentionally lossy for generalized types.
`deobfuscate(obfuscate(doc))` will **no longer equal** the original wherever a
value was generalized (DOB/ADDRESS), **by design**. This affects:
- the offline round-trip checks (some assert byte-exact equality), and
- the P6 run-manifest **round-trip verdict** (`SecurePipeline._write_manifest`
  computes `restored_document == context`).
The verdict must be redefined: **"all *reversible* (tokenized/pseudonymized)
entities restored exactly"** — generalized spans are expected not to restore.
`RoundTrip` gains a `generalized_count`; `matches` ignores generalized spans.

### Other constraints
- **0-PII output is a hard strategy invariant:** `Generalization.generate` must
  never include any part of the raw value (no raw DOB digits, no street number).
  Generalized output is *not* vaulted, so the pre-send guard's `find_leaks`
  (vault-based) won't catch a mistake here — a **unit test must assert** the raw
  value is absent from the generated descriptor.
- Reuse the strategy base class + map seam (PRD §7.3); selection stays principled.
- No raw value ever leaves the boundary (ARCH §5).

## Edge Cases
- **Unparseable DOB / no state in address** → safe generic descriptor, never the
  raw value.
- **Future or implausible date** → still produce an age (or generic) without error.
- **Generalized text containing digits** (e.g. "a 46-year-old") must not look like
  a token (`TOKEN_RE`) — it doesn't, so the deobfuscator leaves it untouched.
- **Same value repeated** → generalization is deterministic per value (same age),
  so consistency holds without the vault.
- **A doc with only generalized entities** → round-trip verdict `matches=True`
  with `generalized_count>0`, `0` reversible mismatches.

## Acceptance Criteria
- [ ] `Strategy.GENERALIZE` exists; `Generalization` implements the base class and
      is registered in the engine's strategy table.
- [ ] `DOB` and `ADDRESS` map to `GENERALIZE`; obfuscating them yields a
      generalized descriptor (`"a N-year-old"`, `"a residential address in X"`).
- [ ] The descriptor contains **no part of the raw value** (unit test).
- [ ] Generalized spans are **not vaulted** and **not restored**; de-obfuscation
      leaves them as-is.
- [ ] Round-trip verdict redefined: reversible entities restore exactly;
      `RoundTrip.generalized_count` reports generalized spans; `matches` ignores
      them. The fixture demo still shows `matches=True`.
- [ ] Zero-leakage harness + fixture tests still pass (generalization removes the
      raw DOB/address, so they don't leak).
- [ ] ruff clean; full suite green.

## Implementation Outline
- `core/models.py`: add `Strategy.GENERALIZE`.
- `obfuscation/strategies/generalization.py`: `Generalization(ObfuscationStrategy)`
  with DOB-age and ADDRESS-region generators + a safe fallback.
- `obfuscation/config.py`: `DOB`/`ADDRESS` → `Strategy.GENERALIZE`.
- `obfuscation/engine/engine.py`: register `Strategy.GENERALIZE` in
  `self._strategies`; in `_replacement`, treat `GENERALIZE` as a non-vaulted path
  (compute descriptor, return `(descriptor, Strategy.GENERALIZE)`), parallel to
  `REDACT`.
- `observability/run_manifest.py`: add `RoundTrip.generalized_count`.
- `pipeline/pipeline.py` (`_write_manifest`): compute the verdict over reversible
  spans only; count generalized spans.
- Tests: `tests/test_strategies.py` (or new `test_generalization.py`),
  `tests/test_engine.py`, `tests/test_run_manifest.py`/`test_secure_pipeline.py`
  (verdict), and fixture/leakage tests (still green).

## File Impact Guess (estimate only)
- `core/models.py`, `obfuscation/strategies/generalization.py` *(new)*,
  `obfuscation/config.py`, `obfuscation/engine/engine.py`,
  `observability/run_manifest.py`, `pipeline/pipeline.py`,
  `tests/test_generalization.py` *(new)*, `tests/test_engine.py`,
  `tests/test_secure_pipeline.py`, `docs/USE-CASES.md` (#1 → done).

## Validation Plan
- Unit: DOB→age across formats + unparseable fallback; ADDRESS→region + no-state
  fallback; **assert raw value absent** from every descriptor.
- Engine: a `GENERALIZE`-mapped span is replaced by a descriptor, not vaulted
  (`vault.restore` of it → None), recorded with `Strategy.GENERALIZE`.
- Round-trip: a doc with DOB+SSN → SSN restores exactly, DOB stays generalized,
  verdict `matches=True` with `generalized_count==1`.
- Integration: demo on the fixture shows the DOB as an age in the redacted doc and
  a `matches=True` verdict; zero-leakage + perf suites unaffected.
