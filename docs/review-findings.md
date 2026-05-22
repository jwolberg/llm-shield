# RAG-Shield — Review Findings (2026-05-22)

A multi-lens review of the built system against `STRATEGY.md`, `docs/PRD.md`, and
`docs/challenge.md` (the authoritative hard requirements). Method: full test
suite + three parallel reviewers (conformance gap analysis, security audit,
correctness/quality). This file is the durable record; remediation status is
tracked inline and in `docs/implementation-notes.md`.

## Verdict

Substantially complete and well-architected: **0 requirements wholly missing**,
and the core crypto / vault / audit guarantees hold under adversarial review.
The review surfaced **one architectural truth that qualifies the headline
promise** (the pre-send guard is bounded by detector recall) and a **family of
string-replacement bugs** that can silently corrupt the round-trip. The security
and correctness reviewers converged on the same root cause from different
directions — the strongest signal in the review.

Baseline: **170/170 tests pass** from the repo root (`python3 -m pytest`). Three
Streamlit-harness tests fail when run from inside `secure-context-pipeline/`
because they resolve a script path relative to cwd — a portability bug, fixed.

## Lens 1 — Strategy-metric verification (empirical)

| STRATEGY metric | Target | Verdict | Evidence |
|---|---|---|---|
| Zero-PII leakage | 100% / ≥100 runs | Holds, but **bounded by detector recall** | `test_zero_leakage_over_100_runs` ✅ — seeds only entity types the detector catches. |
| Restore correctness | 100% incl. inflected/paraphrased | **Partial** | Exact / pseudonym / possessive / unknown-scrub ✅; inflection / co-reference not handled; collision cases were untested + buggy (now fixed). |
| Performance envelope | <15s / <2s / <5ms / <500ms | Holds | All 4 `test_perf` ✅. Caveat: <15s round-trip uses a **mock LLM** (network excluded). |
| Graceful degradation | 100%, no unmasked passthrough | Holds for **low-confidence** | `test_engine` ✅ — redacts entities detected below threshold; does not cover entities never detected (recall boundary). |
| Audit completeness & cleanliness | 100% / 0 raw values | **Holds (structural)** | `AuditEvent` has no raw-value field; `test_audit`, `test_jsonl_audit` ✅. The primary persona's metric, and the strongest. |

## Lens 2 — Conformance (vs challenge.md)

**27 satisfied · 5 partial · 0 missing.** All 7 core components present and real;
all 5 mandated test categories covered. Partials ranked by live-review risk:

1. **Async pipeline partly nominal** — docstrings claimed detection was offloaded
   to an executor, but it ran synchronously inside `async def`. *(Fixed: detection
   now runs via `asyncio.to_thread`; JSONL audit write offloaded too.)*
2. **De-obfuscation lacks inflected/co-reference handling** — and live-review Q2 is
   exactly about co-reference. Documented limitation; frame as a deliberate scope cut.
3. **Strategy swappability not pure-config at the pipeline boundary** — `Pipeline`
   constructs its own `ObfuscationEngine` without exposing `strategies=`.
4. **Tests cwd-sensitive** (170 vs 167). *(Fixed: Streamlit script path resolved
   relative to the package, not cwd.)*
5. **Detector recall is the real-world soft spot** — deny-list diagnoses/meds,
   free-text legal/financial categories with no recognizer, small-model NER for names.

## Lens 3 — Code quality & security

### CRITICAL — pre-send guard is bounded by detector recall
`assert_no_raw_values` → `vault.find_leaks` only checks values **the vault already
minted**. An entity the detector misses is never vaulted, so the guard cannot see
it and it flows to the LLM raw. This is the gap between a *contractual* control and
the *technical* control STRATEGY claims.

**Remediation (partial, honest):** added an independent re-detection backstop that
re-runs the detector on the assembled outbound payload and blocks any detected
entity not covered by a known surrogate. **Caveat that must be stated in the live
review:** this shares the detector's blind spot — it catches *detected-but-not-
obfuscated* leaks (defense-in-depth) but **cannot** catch entities the detector
never recognizes. The true fix is detector recall + an *independent* detection
mechanism (e.g. a second recognizer set or LLM-based scan). Treat detector recall
as a security control, not a best-effort feature.

### CRITICAL — string-replacement collision family (now fixed)
Same root cause: naive/cascading string replacement where one entity's surrogate
collides with another's raw value.
- **Engine `_sweep`** re-replaced already-inserted surrogates → two entities
  collapse into one (`Bob met Carol` restored as `Carol met Carol`).
- **Deobfuscator cascade** — `text.replace` in a loop; a restored raw value that
  matched another surrogate got replaced again → a *different real value* leaks
  into the wrong context.
- **Deobfuscator unanchored substring** — `Sam` rewritten inside `Samsung`.

**Remediation:** deobfuscation now restores in a single non-cascading pass via one
word-boundary-anchored alternation regex (each region replaced once); the engine
sweep runs only over original gap text, never over inserted surrogates. Regression
tests added for the collision case.

### HIGH — async offload (fixed, see conformance #1).
### MEDIUM/LOW
- `vault.restore` / `find_leaks` didn't guard `Fernet.decrypt` → an `InvalidToken`
  crashed the pre-send guard instead of failing safe. *(Fixed.)*
- Pre-send substring match is case-sensitive (brittle as a backstop) — Low, not changed.
- Pseudonyms not collision-checked against source text — Low, documented (re-id risk).
- GENERALIZE descriptor left dangling after restore (`a 46-year-old 1980-03-15`) — Low, open.
- `obfuscation/config.py:is_visible()` is dead code — Low, open.

### Confirmed solid (do not second-guess in review)
Vault per-session key isolation; cross-session non-determinism; real destruction on
logout; token irreversibility; AES-256-GCM store crypto with proper nonces and
envelope encryption; structurally raw-free audit log; no hardcoded secrets.

## Lens 4 — Strategy-doc sanity-check

Two claims in `STRATEGY.md` overstated what the code delivers; both corrected:
1. **Zero-PII leakage / approach** — qualified as bounded by detector recall.
2. **Restore correctness** — inflection/co-reference marked as a known gap.

## The one thing that matters most

The pre-send guard depends on detector recall. That single fact drives the Critical
security finding, the bounded leakage metric, the graceful-degradation caveat, and
live-review Q1/Q5. The collision bugs are fixed; the recall limitation is mitigated
in depth but fundamentally requires better/independent detection — be ready to say so.
