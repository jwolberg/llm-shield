# BUILD NOTES — questions & assumptions about the build

Running answers to design questions about how RAG-Shield works today, with
pointers into the code so they stay verifiable. These describe the **current**
prototype; see [implementation-notes.md](implementation-notes.md) for the dated
decision log and [DEPLOY.md](DEPLOY.md) / [RUNBOOK.md](RUNBOOK.md) for running it.

---

## 1. How are PDF documents stored?

**Short version:** on upload, a PDF's *text* is extracted, encrypted at rest with
AES-256-GCM under a per-user envelope key, and kept in an in-memory dictionary for
the session. The original PDF bytes are **not** retained — only the extracted text.

### The flow (`store/store.py`, `store/extract.py`, `store/kms_mock.py`)

`SecureDocumentStore.put(user_id, filename, data)`:

1. **Extract text.** `extract_text(filename, data)` dispatches on the file
   suffix. For `.pdf` it lazily imports `pypdf` and returns
   `"\n".join(page.extract_text() or "" for page in reader.pages)` — i.e. the
   per-page text concatenated with newlines. `.txt` is decoded directly; `.docx`
   uses `python-docx`. Anything else raises `UnsupportedDocumentError`.
   (`store/extract.py`.)
2. **Envelope-encrypt.** The mock KMS mints a fresh per-document data key (DEK)
   and returns it plus a `wrapped_dek` (the DEK encrypted under the *user's*
   master key). The extracted text is encrypted with `AESGCM(dek)` and a random
   12-byte nonce; the stored ciphertext is `nonce || AES-256-GCM(text)`.
   (`store/store.py:46-53`.)
3. **Store in memory.** A `_StoredDocument(owner_id, filename, wrapped_dek,
   ciphertext)` is saved in `self._documents`, keyed by a random `doc_id`
   (`secrets.token_urlsafe(12)`), which is returned to the caller.

`get(user_id, doc_id)` enforces ownership *and* decrypts: a missing doc and a
doc owned by someone else raise the **same** `DocumentAccessError` ("don't leak
existence"), and decryption requires unwrapping the DEK with the requesting
user's key — so a wrong user fails both the ownership check and the crypto unwrap
(`store/store.py:55-62`). `list_documents` returns only the caller's own
`doc_id + filename` (never another user's, never the contents).

### What this means in practice

- **Encrypted at rest, per-user.** Each document is encrypted under its own DEK,
  wrapped by the owner's master key (envelope encryption). This is the
  AES-256-GCM / per-user-key requirement (challenge R1, PRD §7.1).
- **Only text is kept.** Layout, fonts, images, and the original binary are
  discarded at extraction time. Downstream detection/obfuscation operate on the
  extracted text, so a scanned/image-only PDF (no embedded text) yields little or
  nothing to protect — `pypdf`'s `extract_text()` returns empty for those.
- **In-memory and ephemeral.** `self._documents` is a plain dict in one process.
  In the Operator Console the store lives in `st.session_state`, so uploads
  persist for the running session only and are lost on restart, redeploy, or
  scale-out. This is why the Cloud Run deploy pins a single instance with session
  affinity (DEPLOY.md §4, §9).
- **Mock KMS.** Keys are generated in-process by `MockKMS`. The envelope shape is
  deliberately the same one a real **Cloud KMS** integration (or a persistent
  SQLCipher/encrypted-file backend) would reuse unchanged (`store/store.py`
  module docstring; DEPLOY.md §9).
- **The bundled samples** (`clinic_legal_record.pdf`, `legal_settlement_record.pdf`,
  `financial_portfolio_review.pdf`) are preloaded into the store on Operator
  startup via `tests/fixtures.SAMPLE_PDFS`; they go through the exact same
  extract→encrypt→store path as a user upload.

### Assumptions / gaps

- No persistence: a production deploy needs a durable, encrypted store + a shared
  audit sink (DEPLOY.md §9).
- Extraction fidelity is whatever `pypdf` yields; complex tables/columns may
  extract in a different reading order than they appear. The fixture generator
  (`scripts/make_fixture_pdf.py`) renders monospace and word-wraps only at spaces
  precisely so multi-character entity values survive extraction intact.

---

## 2. How does the detector decide what gets flagged — and can that be modular?

**Short version:** detection is a typed **entity catalog** matched by Presidio
(spaCy NER + custom regex/deny-list recognizers); each detection carries a
confidence score, and a separate per-entity **strategy map** decides what happens
to it. **Yes, it is already modular** — choosing *not* to tokenize/pseudonymize a
type is a one-line config change today (that is exactly how clinical facts are
kept visible).

### What gets flagged (`detection/`)

- **The engine.** `PresidioDetector` wraps a Presidio `AnalyzerEngine` backed by
  the spaCy `en_core_web_sm` model, plus our custom recognizers
  (`detection/detector.py`). `detect(text)` returns a list of `EntitySpan`s with
  `entity_type`, `category`, `start/end`, `value`, and `confidence`.
- **Two sources of detections:**
  - **Presidio built-ins**, remapped to our catalog names via `BUILTIN_LABEL_MAP`
    — `PERSON→NAME`, `EMAIL_ADDRESS→EMAIL`, `PHONE_NUMBER→PHONE`, `US_SSN→SSN`,
    `US_ITIN→TAX_ID` (`detection/recognizers.py`). spaCy NER finds names; Presidio's
    pattern recognizers find SSNs, emails, phones, etc.
  - **Custom `PatternRecognizer`s** for the domain entities Presidio has no
    recognizer for: MRN, CASE_ID, ACCOUNT_NUMBER, ADDRESS, explicit-calendar DOB,
    and deny-list DIAGNOSIS/MEDICATION, money-pattern SETTLEMENT_TERMS/TRANSACTION,
    etc. These are regex + context words (e.g. an `Acct No.` prefix, or a "born"
    near a date). (`detection/recognizers.py`.)
- **The catalog is the filter.** `detection/config.py` defines `ENTITY_CATALOG` —
  a tuple of `EntityDefinition(name, category, min_confidence, enabled)` across the
  four stable categories (`PII / PHI / LEGAL / FIN`). After Presidio runs,
  `category_for(entity_type)` drops anything **not** in the catalog ("Presidio
  found something outside our catalog — ignore", `detector.py:74-76`). So *names,
  dates, numbers* get flagged only if (a) a recognizer matched them and (b) the
  resulting type is a catalog entry.
- **DATE_TIME is deliberately not mapped.** spaCy tags relative refs ("today",
  "pending") as `DATE_TIME`; mapping that to DOB would redact noise. A precise
  DOB pattern handles real calendar dates instead, and its base confidence is set
  *below* threshold so a bare date (e.g. a lab-collection date) isn't mis-read as a
  birth date unless DOB context ("born", "dob") boosts it (`recognizers.py`).

### Confidence → what happens (fail-safe)

- The detector **never silently drops** low-confidence hits — surfacing them lets
  the obfuscation engine decide (`detector.py` module docstring, PRD §8).
- Each catalog entry has a `min_confidence` (default `0.5`, overridable per type;
  the global default is the `DETECTION_CONFIDENCE_THRESHOLD` env var). In the
  engine, a span whose `confidence < min_confidence` is **redacted entirely** —
  replaced with an opaque, value-free, non-reversible marker like
  `[REDACTED_PHI]` (`obfuscation/engine/engine.py`, `redaction_marker`). Redaction
  is the safe default for "we think this is sensitive but aren't sure".

### How each flagged type is handled — the strategy map (`obfuscation/config.py`)

`STRATEGY_BY_ENTITY` maps every entity type to a `Strategy`:

- **TOKENIZE** — opaque reversible token (`[PII_SSN_a1b2]`). For identifiers with
  no reasoning value: SSN, MRN, CASE_ID, ACCOUNT_NUMBER, TAX_ID, …
- **PSEUDONYMIZE** — a realistic fake of the same shape (helps the LLM reason):
  NAME, EMAIL, PHONE, CLIENT_IDENTITY.
- **GENERALIZE** — a descriptor + reversible token: DOB → `"a 47-year-old
  [PII_DOB_…]"`, ADDRESS → region + token.
- **DEFAULT_STRATEGY = TOKENIZE** for any unmapped/unknown type (fail-safe: never
  emit a realistic pseudonym for something we don't understand).

### The modular part — "don't tokenize/pseudonymize some types"

This already exists and is config-driven; three independent knobs, all in code
that's explicitly designed to be the *only* place you touch:

1. **Keep a type visible (don't obfuscate it at all).** Add it to
   `VISIBLE_ENTITY_TYPES` in `obfuscation/config.py`. Today that set is
   `{DIAGNOSIS, MEDICATION, LAB_RESULT}` — clinical *facts* are the meaning the
   model needs and aren't among HIPAA's 18 Safe Harbor identifiers, so they're
   detected but left in place ("hide identity, keep facts"; Phase 9). `is_visible()`
   gates this, and `ObfuscationEngine(visible_types=…)` lets a caller override the
   set at runtime, not just at config time.
2. **Change *how* a type is obfuscated.** Edit its entry in `STRATEGY_BY_ENTITY`
   (tokenize ↔ pseudonymize ↔ generalize). Pseudonymizing a clinical fact is never
   appropriate (it would assert a *wrong* condition), so for those the real choice
   is tokenize vs. visible.
3. **Add/remove a detectable type, or tune its sensitivity.** Edit `ENTITY_CATALOG`
   (and add a recognizer if Presidio has no built-in). Per the catalog docstring,
   "adding an entity type is a change *here only* — zero changes to obfuscation or
   vault logic." `min_confidence` is per-entity in the same place.

So the answer to "could it be made modular later?" is: **the mechanism is already
modular at the config layer.** What's *not* built yet is exposing it as
**runtime/operator-facing policy** — e.g. a per-tenant or per-document toggle in
the UI, or a compliance-owned policy file. The config docstring already calls out
candidate deployment choices (tokenize ultra-rare diagnoses; keep 42 CFR Part 2
substance-use / behavioral-health data tokenized). Promoting `VISIBLE_ENTITY_TYPES`
+ `STRATEGY_BY_ENTITY` from module constants to a loaded policy object would be a
contained change.

### Assumptions / gaps

- **Recall is a security control.** An entity the recognizers don't detect is not
  obfuscated downstream — so detection misses are the main risk, not false
  positives (a false positive just over-redacts). Free-text legal entities like
  CASE_STRATEGY and non-monetary SETTLEMENT_TERMS have no deterministic pattern and
  are known gaps (`recognizers.py` docstring; implementation-notes).
- **The backstop.** Because recall can't be perfect, a fail-closed **pre-send
  0-PII guard** (vault check + an independent re-detection on the actual outbound
  payload) runs before anything crosses the boundary; if a raw identifier survived,
  the call is blocked and nothing is sent. The Operator Console reports that guard's
  verdict directly (see implementation-notes, "step-2 payload verdict").

---

## 3. How do we interpret the Secure Store requirements (challenge R1 / PRD §7.1)?

**Short version:** the requirement reads loosely ("encrypted at rest with AES-256;
each user isolated by a unique key; retrievable only with the correct user key"),
and the same idea is restated in three docs. Four phrases each hide an interpretive
fork; the build resolves all four the *strong* way. The only place we deviate from
the written `[DECISION]` is the storage backend (in-memory, not SQLCipher). For the
storage mechanics themselves, see §1 — this section is about how we read the words.

### Fork 1 — "unique key per user" → a key *hierarchy*, not one flat key

The literal phrase allows the naive reading (one key per user, encrypt every doc
with it). The PRD `[DECISION]` deliberately picks **envelope encryption** instead,
because that is what makes it "KMS-compatible":

- **Per-user master key (KEK)** — 256-bit, minted lazily, never leaves the KMS
  (`store/kms_mock.py:29-34`). *This* is the "unique key per user."
- **Per-document data key (DEK)** — a fresh key per upload, wrapped by the user's
  KEK and stored beside the ciphertext (`store/store.py:48`, `kms_mock.py:36-41`).

So we read "unique key per user" as **the KEK is the unique root of trust**; each
document gets its own DEK under it. This is the AWS/Cloud KMS `GenerateDataKey`
shape, so swapping in a real KMS is a change in `kms_mock.py` only.

### Fork 2 — "each user's data is isolated" → *cryptographic* isolation, not just an ACL

Isolation is enforced by the cipher, not only an ownership check: a DEK wrapped
with user A's KEK cannot be unwrapped with B's — it raises `KmsError` on the GCM
auth-tag failure (`kms_mock.py:43-48`). Even if the ownership check were bypassed,
B still could not read A's data.

### Fork 3 — "retrievable only with the correct user key" → two layers, fail-closed

`get()` enforces this twice (`store/store.py:55-62`):

- **Ownership.** A missing doc and a not-owned doc raise the **same** error
  (`"document not found for this user"`), so doc IDs can't be enumerated — "not
  found" and "not yours" are deliberately indistinguishable (`store.py:57-59`).
- **Crypto.** Past that check, decryption still requires unwrapping the DEK with the
  caller's KEK. `list_documents` returns only the caller's own `id+filename`, never
  contents (`store.py:64-70`).

### Fork 4 — "AES-256" → AES-256-**GCM** (authenticated)

The requirement only says "AES-256"; we read it as **GCM**, not raw CBC/ECB. Stored
form is `nonce || AESGCM(text)` (`store.py:36,50`). The GCM auth tag gives
tamper-detection *and* is the mechanism that makes a wrong-key read **fail** rather
than return garbage (Fork 2).

### Two interpretations worth stating explicitly

- **"Encrypted at rest" = the extracted *text* is encrypted; the original bytes are
  discarded.** Only `nonce || AESGCM(text)` is kept — the original PDF/DOCX binary
  is never persisted (`store.py:47,50-52`). Arguably *stronger* (less raw data
  retained), but it means layout/images are dropped and a scanned, image-only PDF
  yields nothing to protect.

### Assumptions / gaps

- **"At rest" is in-memory, not durable — the one deviation from the `[DECISION]`.**
  PRD §7.1 picks SQLite+SQLCipher *or* an encrypted file store; the prototype uses
  an in-memory `dict` (`store.py:44`). The crypto requirement (AES-256-GCM, per-user
  envelope, retrievable only with the key) is fully met *in stored form*, but "at
  rest" here means "ciphertext held in-process," not "on durable disk." The envelope
  shape is built to drop into SQLCipher/file unchanged (`store.py:9-11`). This is the
  one a strict reviewer can challenge, so we sign off consciously: **requirement
  satisfied, persistence decision deferred** (also DEPLOY.md §9).
