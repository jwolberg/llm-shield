# Feature Spec

## Feature Request
- Original request: Expand the Streamlit ops console (`observability/streamlit_app.py`)
  from the current View-A-only audit timeline into a richer, demo-grade page with:
  1. **Overall architecture** — visual/explanatory overview of the pipeline
     (store → session → detect → obfuscate → pre-send 0-PII guard → LLM →
     de-obfuscate → restore, with the per-session vault and audit).
  2. **Source test documents** — surface the document(s) used for testing,
     including a PDF source (current fixtures are TXT only).
  3. **A flow** — step-by-step visualization of a request through the pipeline.
  4. **Logging messages that highlight tagged information** — audit events with
     the detected/tagged entities (types + token ids) emphasized.
  5. **The redacted/obfuscated document** — what the document looks like after
     detection + obfuscation (the exact text sent to the LLM, entities highlighted).
  6. **A comparison check of restored vs. original** — confirm the round-trip is
     correct.
- Constraint flagged in the request: the Streamlit console is the Tier-2,
  **View-A-only, read-only, shareable** surface (PRD §7.9). Sections 5–6 want
  transformation data that is View B territory. The spec must reconcile the
  §7.9 trust separation so the shareable console never leaks a raw value or
  becomes a vault backdoor.

## Problem Statement
- **What it solves:** the current Streamlit console shows only the audit timeline.
  A reviewer/demo audience can't *see* the security story — what was tagged, what
  the redacted document looks like, that the round-trip is correct, or how the
  pieces fit together. The request is to make the console a self-explanatory
  demonstration of the pipeline.
- **Who experiences it:** the security/compliance reviewer and demo/live-review
  audience (docs/USERS.md) — they must build trust quickly and, ideally, from a
  browser.
- **Why it matters:** "verifiable by inspection" is a graded property (challenge
  / PRD §11). A richer console makes the zero-leakage + correct-restore story
  legible without reading code — *as long as it does not itself leak raw data*.

## Target User and Workflow
- **Primary user:** security/compliance reviewer (View A consumer). Secondary:
  demo presenter.
- **Current workflow:** run `python demo.py` (writes the audit JSONL) → open the
  Streamlit page → see the audit timeline table only.
- **Desired workflow:** open the Streamlit page and see, in one place: the
  architecture, which source document was processed (incl. a PDF), the per-step
  flow, the audit timeline with tagged entities emphasized, the redacted
  document the LLM saw, and a **round-trip verification verdict** — all without
  any raw sensitive value appearing on the page.

## Success Condition
- The Streamlit console renders all six requested sections, the page contains
  **zero raw sensitive values** (provable by test), and the round-trip
  correctness is demonstrated as a verified verdict. The PRD §7.9 trust
  separation is preserved (the shareable console stays 0-PII; raw side-by-side
  stays in the in-process View B).

## Scope

### In scope
- **A 0-PII "run manifest"** (new persisted artifact, JSON): written **in-boundary**
  by `demo.py`/the pipeline, read by the console. Contains only safe-to-share
  fields:
  - source-document metadata (filename, type/extension, char/word counts) — **not** raw content;
  - the **redacted/obfuscated document text** (the obfuscated context — already
    0-PII; it is what is sent to the external LLM) and the **obfuscated payload**;
  - **entity tags**: entity `type` + `category` + `token id` + char offsets
    **over the obfuscated text** (never raw values, never offsets into raw text
    in a way that reveals content);
  - **flow step statuses** (uploaded, detected N, obfuscated N, guard passed,
    LLM called, restored, vault destroyed);
  - **round-trip verification result**: `restored_matches_original` (bool),
    entity count, mismatch count — computed in-boundary; only the verdict is
    persisted.
- **Streamlit console sections** rendering from the manifest + audit JSONL:
  1. Architecture (static markdown/diagram).
  2. Source document(s) (metadata + the redacted text; PDF supported).
  3. Flow (per-step status from the manifest).
  4. Audit timeline (existing View A) with tagged entities emphasized.
  5. Redacted/obfuscated document with detected entities highlighted (offsets
     over the obfuscated text).
  6. Round-trip verification verdict (✓/✗ + counts), **not** raw side-by-side.
- **A PDF fixture** in `tests/fixtures/` (e.g. a PDF rendering of the existing
  clinic/legal record) and a way for the demo to process it, so "source PDF docs
  used for testing" is real and the store's PDF path is exercised.
- **Tests**: manifest builder (0-PII guarantee), round-trip verification field,
  new console helpers, PDF fixture extraction, and an `AppTest` render asserting
  no raw value on the page.

### Out of scope
- Showing the **raw original ↔ restored side-by-side** in the shareable console.
  That stays in the in-process **View B** (`observability/inspector.py`, run by
  `demo.py`), which is privileged and never persisted.
- Running the live pipeline *from* the console (it stays read-only over the
  store) or any interactive query input.
- Auth/access control for a privileged browser View B (future; noted only).
- Multi-run history / dashboards; the manifest is the latest run.

## Constraints
- **Technical:**
  - The console is a separate process; it can only read persisted files
    (audit JSONL + the new manifest). It must not import the live pipeline state.
  - The manifest is written **inside the trust boundary** by the demo/pipeline.
  - Streamlit is an optional `[observability]` extra; the console must keep using
    only pure-Python + `rich`/`streamlit` (no detection/crypto stack), so the
    Tier-2 image stays light. Manifest *building* may live with the pipeline
    (in-boundary) and may use those deps.
- **Product / security (PRD §7.9, §9; ARCH §5):**
  - **Never persist a raw value** anywhere the console reads. The redacted/
    obfuscated text and the obfuscated payload are 0-PII (already destined for an
    external LLM) and are safe; original and restored raw text are **not** and
    must not enter the manifest.
  - The console must **not become a vault backdoor** and must not decrypt anything.
  - Reuse the existing `payload_pii_leaks`/pre-send-guard idea to *assert* the
    manifest is 0-PII before writing it (fail-closed).
- **Existing-pattern constraints:** reuse `audit_display_rows`/`event_counts`
  (console.py), `read_events`/`JsonlAuditLog` (jsonl_sink.py), and the View B
  highlight logic (inspector.py) where applicable; keep UI thin over testable
  helpers; lazy-import `streamlit`.

## Edge Cases
- **Missing/empty manifest** (demo not run, or `AUDIT_LOG_PATH`/manifest path
  unset): the console shows guidance, not an error.
- **Round-trip mismatch** (`restored_matches_original == false`): must be shown
  prominently (✗ + mismatch count), not hidden — a mismatch is a real signal.
- **Pseudonyms in the redacted text**: realistic fake values are safe to show
  (they are what the LLM received) but must be labeled as surrogates, not raw.
- **PDF extraction differences** (whitespace/newlines from `pypdf`) may shift
  entity offsets vs. the TXT version — offsets must be computed against the
  extracted text actually processed.
- **Manifest path vs. audit path**: both must point at the shared location used
  by the demo and the console (docker volume / env).

## Acceptance Criteria
- [ ] A 0-PII run manifest is written by the demo in-boundary and read by the
      console; a test greps the manifest for known raw values and finds none.
- [ ] The console renders six sections: architecture, source document(s), flow,
      audit timeline (tagged entities emphasized), redacted document (highlighted),
      round-trip verdict.
- [ ] The redacted-document section shows the obfuscated text with detected
      entity spans highlighted by type + token id; no raw value appears.
- [ ] The round-trip section shows a verified verdict (✓ restored matches
      original, with entity/mismatch counts); the raw side-by-side does **not**
      appear in the console.
- [ ] A PDF fixture exists under `tests/fixtures/`, is extracted by the store,
      and can be the demo's source document; a test asserts extraction works.
- [ ] `AppTest` renders the page with a populated manifest and asserts: no raw
      value present, all six section headers present, verdict shown.
- [ ] Manifest building is fail-closed: if the would-be manifest contains any
      raw value (vault-known), writing is blocked (reuses the guard idea).
- [ ] ruff clean; full suite green; `docker-compose up` still serves the console.

## Implementation Outline
- **Manifest model + writer (in-boundary):** a new module (e.g.
  `observability/run_manifest.py` or `pipeline/run_manifest.py`) defining the
  0-PII manifest dataclass + `to_json`/`from_json` + a `build_manifest(...)` that
  takes the original text, detected spans, `PipelineResult`/`AnswerResult`, source
  metadata, and the de-obfuscated-document round-trip result, and **asserts 0-PII**
  (via the vault's `find_leaks` / `payload_pii_leaks`) before returning. Offsets
  are computed over the **obfuscated** text.
- **Demo wiring:** when a manifest path is set (alongside `AUDIT_LOG_PATH`), the
  demo computes the round-trip (`deobfuscate(obfuscated_document) == original`),
  builds the manifest, and writes it. Raw original/restored stay in the in-process
  View B render only.
- **Console:** extend `streamlit_app.py` with the six sections, reading the
  manifest (new reader) + audit JSONL; add pure helpers (manifest load, redacted-
  text highlight rows, flow rows) to `observability/console.py` so they're
  testable without streamlit.
- **PDF fixture:** add `tests/fixtures/clinic_legal_record.pdf` (generated from
  the TXT content) + a loader option; exercise the store's `_extract_pdf`.
- **Likely systems:** observability (console + manifest + streamlit), pipeline
  (manifest build hook), store (PDF path), tests/fixtures, docker-compose
  (manifest on the shared volume).

## File Impact Guess (estimate only)
- `secure-context-pipeline/observability/streamlit_app.py` — new sections.
- `secure-context-pipeline/observability/console.py` — new pure render helpers.
- `secure-context-pipeline/observability/run_manifest.py` *(new)* — manifest model + builder + reader + 0-PII assertion.
- `demo.py` — build/write the manifest in-boundary; compute round-trip.
- `secure-context-pipeline/tests/fixtures/clinic_legal_record.pdf` *(new)* + `__init__.py` loader option.
- `secure-context-pipeline/tests/test_run_manifest.py` *(new)*, `test_console.py`, `test_inspector.py`, `test_fixtures.py` — coverage.
- `docker-compose.yml` — manifest path on the shared volume.
- `docs/PRD.md` §7.9 — note the manifest + the View A/B persistence boundary (doc).

## Validation Plan
- Unit: manifest builder produces a 0-PII manifest (grep-style assert no raw
  value; round-trip verdict correct on a known match and a forced mismatch);
  new console helpers; PDF extraction.
- Integration: run the demo with manifest path set → manifest file is 0-PII;
  `AppTest` renders all six sections with no raw value and shows the verdict.
- Reproducibility: `docker-compose up` serves the expanded console; manifest on
  the shared volume; refresh shows the latest run.
- Regression: full pytest suite + ruff clean; existing demo CLI (View B raw
  side-by-side) unchanged.
