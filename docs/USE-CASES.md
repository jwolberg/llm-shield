# Use Cases & Open Product Issues

> **One-sentence framing.** LLM-Shield lets professional-services firms use
> external LLMs for reasoning, summarization, drafting, and workflow assistance
> over sensitive documents by replacing raw identifiers and privileged values
> with session-scoped, **semantic** tokens that preserve context without exposing
> reconstructable private data.

This document captures the *product* use case (what the system is actually for),
the good and hard use cases, and the **open issues** — the gap between that
vision and what the prototype does today. These are product/design questions, not
bugs.

---

## The core insight: semantic obfuscation, not redaction

The use case is **not** "strip out all sensitive information and ask the LLM to
reason over blanks." That destroys the value:

```
John Smith, DOB 4/12/1968, was prescribed Metformin after an A1C of 8.2.
  ↓  (useless)
[REDACTED] [REDACTED] [REDACTED] [REDACTED].
```

The real job is to **hide identity while preserving meaning**:

```
[PHI_PATIENT_01], a 58-year-old male, was prescribed [PHI_MEDICATION_01]
after an elevated A1C lab result of 8.2.
```

The LLM still knows: there's a patient, with age/sex context, a medication, a
relevant lab result, and the clinical relationship between them — but not the
name, DOB, or other identifiers. The model needs to reason over **meaning**, not
memorize **identity**.

### Preserve vs. hide

| Preserve (the LLM needs this) | Hide (never leaves the boundary) |
|---|---|
| Role, relationship, category | Identity (name, client, patient) |
| Sequence, timeline | Exact identifiers (SSN, MRN, account, case id) |
| Magnitude / ranges | Direct contact info |
| Clinical / legal / financial meaning | Raw privileged values |
| Document structure | Unique facts that allow reconstruction |

---

## Three levels of transformation

1. **Tokenize identifiers** — names, emails, phones, SSNs, MRNs, account numbers.
   Removes identity, preserves *role* (`John Smith → [PHI_PATIENT_01]`).
2. **Generalize sensitive attributes** — DOBs, balances, amounts, locations,
   dates. Preserves *reasoning context* without exact values
   (`DOB 4/12/1968 → 58-year-old`; `$2,431,211 → high-net-worth (~$2–3M)`;
   `123 Main St → residential address in California`).
3. **Policy-block or locally summarize privileged content** — legal strategy,
   sensitive clinical notes, confidential recommendations. The value itself is
   sensitive, so replacing names isn't enough: block the external call, use a
   local model, require approval, or send only a highly abstracted version.

---

## Good use cases (the demo sweet spot)

**1. Medical chart summarization** *(cleanest demo).*
Raw: `Robert Johnson, DOB 7/9/1954, MRN 882193, has Type 2 diabetes, hypertension,
prescribed Metformin and Lisinopril.` → Obfuscated for the LLM with identity hidden
but conditions/medications/relationships intact → LLM summarizes → restored for the
user. Audit proves no raw PHI left.

**2. Legal memo risk summary.** Identify litigation risk while client identity,
opposing party, settlement numbers, and matter id are hidden. *Caveat:* the legal
**strategy** may itself be privileged — see Level 3.

**3. Financial document review.** Identify planning risks while account numbers,
tax ids, addresses, and names are hidden but asset classes, rough ranges, and
transaction patterns remain (range-preserving obfuscation).

**4. Compliance review.** "What regulated identifiers does this file contain?" —
a perfect fit, because the **exact values don't matter** at all.

## Hard / bad use cases (need a different architecture)

| Task | Why naive obfuscation fails | Better architecture |
|---|---|---|
| **Identity resolution** ("is John Smith the same as J. Smith?") | tokens hide the alias relationship | resolve **inside** the boundary; expose only the result (`[PATIENT_01] and [PATIENT_02] are likely the same person`) |
| **Exact calculations** (tax exposure from exact balances/dates) | ranges/tokens lose precision | compute **locally**; send only derived safe facts to the LLM, restore at the end |
| **Privileged strategy** (work product, settlement bottom-lines) | replacing names doesn't help — the *content* is privileged | block external use, use a local model, require approval, or send an abstracted version |

---

## Where LLM-Shield stands today vs. this vision

Grounded in the current code (`obfuscation/config.py`, `obfuscation/strategies/`,
`obfuscation/engine/engine.py`):

- **Level 1 (tokenize) — done, and better than `[REDACTED]`.** Tokens carry
  category + type (`[PHI_DIAGNOSIS_a3f2]`), so role survives. Pseudonymization is
  type-preserving (a fake name stays a plausible name).
- **Level 2 (generalize) — not implemented.** `DOB` is pseudonymized to a
  *random* fake date, so **age context is lost/wrong** (not "58-year-old").
  Amounts/accounts are tokenized (opaque), not turned into ranges. Addresses
  become a *different* fake address, not "residential address in California."
- **Level 3 (policy / block / local-summarize) — not implemented.** There is no
  classification of privileged sections and no block/approve/local path. The
  free-text legal types (`CASE_STRATEGY`, `SETTLEMENT_TERMS`) aren't even detected
  yet, so privileged *strategy* can pass through raw — a real exposure for the
  legal use case.
- **The fail-safe destroys context.** Low-confidence detections become a bare
  `[REDACTED]` (`engine.py`) — exactly the "useless" output above.
- **A granularity tension.** `DIAGNOSIS`, `MEDICATION`, and `LAB_RESULT` are
  currently **tokenized** (hidden). But in the medical use case the *condition*
  ("diabetes", "A1C 8.2") is the clinically-relevant fact the LLM needs, while the
  *identity* (name/DOB/MRN) is what must be hidden. Tokenizing the diagnosis may
  **over-hide** the meaning the product is supposed to preserve.

---

## Open product issues

1. **Add Level-2 generalization** as a third strategy alongside tokenize/
   pseudonymize: `DOB → age/age-band`, `amount → range`, `address → region/state`,
   `exact date → relative/era`. This is the single biggest lever for "useful to
   the LLM."
2. **Distinguish "identifying" from "meaningful."** Per type *and per task*, decide
   what to hide vs. keep visible. Should `diabetes` / `A1C 8.2` stay visible while
   only name/DOB/MRN are obfuscated? Today the strategy map hides them.
3. **Add a Level-3 policy layer for privileged content.** Detect privileged
   sections (legal strategy, settlement bottom-lines, work product) and route them:
   block external, use a local model, require approval, or send an abstracted
   summary. Today they're neither detected nor policy-gated.
4. **Replace the context-destroying redaction fail-safe.** Prefer a *typed*
   fallback (`[REDACTED_PHI]`) or generalization over bare `[REDACTED]`, so a
   low-confidence detection still preserves category/role.
5. **Support "compute locally, expose derived facts."** A hook to run in-boundary
   computation (identity resolution, exact tax math) and feed only the obfuscated
   *result* to the LLM. Enables the hard use cases safely.
6. **Make obfuscation task-aware.** Compliance scans need zero exact values;
   calculations need precision. Aggressiveness/strategy could depend on the task.

These extend, not contradict, the existing design: the strategy map
(`obfuscation/config.py`) and the strategy base class are already the seam where
a `GENERALIZE` strategy and a policy layer would plug in. Items 3 and 5 are the
most security-significant (privileged content + minimizing what's sent at all);
items 1 and 4 are the biggest "usefulness" wins. See also README "Known gaps" and
PRD §7.3 (strategy map).

---

## Recommended handling (roadmap)

Not all six belong in a focused prototype. Triage:

**Build now (high value, low risk).**
- **#4 typed redaction fallback — DONE.** `[REDACTED]` → `[REDACTED_<CATEGORY>]`
  (e.g. `[REDACTED_PHI]`), so a low-confidence redaction keeps its role instead of
  becoming a useless blank. (`obfuscation/engine/engine.py:redaction_marker`.)
- **#1 `GENERALIZE` strategy — NEXT (spec first).** The big "usefulness" lever:
  `DOB → age band`, `amount → range`, `address → region`. Spec must decide
  *one-way* (lossy, nothing to restore) vs. *hybrid token + descriptor*
  (restorable, richer, slightly more quasi-identifying). Plugs into the strategy
  base class + map.

**Decide, then config (policy call, near-zero code).**
- **#2 identifying-vs-meaningful toggle — DONE (mechanism).** `VISIBLE_ENTITY_TYPES`
  (default empty = conservative) lets a deployment keep clinical/financial *facts*
  visible (e.g. `DIAGNOSIS`/`MEDICATION`/`LAB_RESULT`) while identity stays hidden.
  The *default policy* (treat a bare diagnosis as PHI, or as non-identifying
  context?) is a **compliance-owner decision**, intentionally left conservative.

**Minimal-now-or-defer (most security-significant, larger).**
- **#3 privileged-content policy.** A minimal version — detect privileged-section
  markers ("ATTORNEY WORK PRODUCT", "CASE STRATEGY") and **block the external
  call** for those sections — is worth building if the legal use case is a priority
  demo. Full routing (local model / approval / abstraction) is production.

**Roadmap / production (don't build for the prototype).**
- **#5 compute-locally, expose-derived-facts** — partly possible today (a caller
  can pre-compute and inject derived facts); a real framework is next-day.
- **#6 task-aware obfuscation** — a "task profile" config layer over the strategy
  map; defer.

**Sequence:** #4 (done) → #2 toggle (done) → **#1 GENERALIZE (spec → build)** →
#3 minimal block (if legal is a priority) → #5/#6 roadmap.
