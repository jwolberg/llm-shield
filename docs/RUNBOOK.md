# RUNBOOK — how to run RAG-Shield

Everything you can run today, in order. All commands are run **from the repo
root** (`rag-shield/`). No API key is needed anywhere — without one, an offline
mock LLM is used so every path works out of the box.

The bundled sample document is `secure-context-pipeline/tests/fixtures/clinic_legal_record.pdf`
(a "CONFIDENTIAL CLIENT INTAKE" record spanning PII / PHI / legal / financial).

---

## 0. One-time setup

Requires **Python 3.10+**.

```bash
pip install -e ".[dev,observability]"          # app + pytest/ruff + streamlit
python -m spacy download en_core_web_sm         # the detector's NLP model (required)
```

> If you only want the demo + tests (no browser consoles), `pip install -e ".[dev]"`
> is enough. The spaCy model is required for both the demo and the tests.

---

## 1. Run the full pipeline on the bundled PDF (the demo)

Runs the whole flow on the preloaded PDF — upload → login → detect → obfuscate →
pre-send 0-PII guard → LLM → de-obfuscate → restore → logout — and prints it.

```bash
python demo.py
```

What you'll see in the terminal:
- **View B (privileged):** the original document with detected entities
  highlighted, the exact 0-PII payload sent to the LLM, and the restored answer.
- **View A (shareable):** the audit timeline (token ids + types only).
- Confirmation that the outbound payload and the audit log contain **no raw values**.

To also write the files the browser console reads (see step 3), set the env var:

```bash
AUDIT_LOG_PATH=audit.jsonl python demo.py       
 # writes audit.jsonl + run_manifest.json
```

(Plain `python demo.py` stays fully in-memory and writes nothing.)

---

## 2. Run the automated test suite

158 tests, including the bundled PDF fixture, the 5 mandated scenarios, a
100-run zero-leakage check, and the performance benchmarks.

```bash
pytest                                           # full suite
pytest -q                                        # quieter
ruff check secure-context-pipeline demo.py       # lint
```

Useful subsets:

```bash
pytest secure-context-pipeline/tests/test_fixtures.py    
# PDF fixture: extraction + coverage
pytest secure-context-pipeline/tests/test_leakage.py    
 # 100-run zero-leakage harness
pytest secure-context-pipeline/tests/test_perf.py       
 # the 4 performance benchmarks
```

> If `pytest`/`ruff` aren't on your PATH, use `python -m pytest` / `python -m ruff`.

---

## 3. View the results in a browser — Audit Console (shareable, read-only)

A 6-tab, **0-PII** view of the most recent demo run: architecture, source
document, flow, audit timeline, the redacted document the LLM saw, and a
round-trip verdict. It reads only the files step 1 wrote — it never shows raw
values.

```bash
# 1) populate (same as step 1, with the env var):
AUDIT_LOG_PATH=audit.jsonl python demo.py
# 2) serve at http://localhost:8501 (same env var so it finds the files):
AUDIT_LOG_PATH=audit.jsonl streamlit run secure-context-pipeline/observability/streamlit_app.py
```

> Shows **"No run manifest found"**? You skipped the populate step, or started
> streamlit without `AUDIT_LOG_PATH`.

---

## 4. Upload your own PDF and obfuscate it — Operator Console (privileged)

An interactive, **in-boundary** console: upload a PDF/DOCX/TXT (encrypted at rest,
per-user key), pick it from a dropdown of stored documents, and obfuscate it.
Because it handles raw data it may display raw values — it is deliberately
*separate* from the shareable Audit Console above.

```bash
streamlit run secure-context-pipeline/observability/operator_app.py
```

Then in the browser (http://localhost:8501):
1. **Upload a document** (`.pdf` / `.docx` / `.txt`) — it's text-extracted and
   encrypted on store.
2. Pick it under **Choose a stored document**.
3. Enter a question and click **Obfuscate & run** to see the original (highlighted),
   the 0-PII payload, the restored answer, and the audit.

Uploaded documents persist **in memory for the running session only**.

---

## 5. One command, reproducible (Docker)

Builds a pinned environment, runs the demo, and serves the Audit Console.

```bash
docker-compose up
```

- Runs `python demo.py` against the bundled PDF.
- Serves the **Audit Console** (step 3) at **http://localhost:8501** — refresh once
  the demo run finishes writing the store.
- (The interactive Operator Console from step 4 is a local dev tool; it isn't part
  of `docker-compose up`.)

---

## 6. Use a real LLM (optional)

By default everything uses an offline mock LLM. To call a real model:

```bash
cp .env.example .env
# edit .env: set OPENAI_API_KEY=...   (model id is configurable via LLM_MODEL)
```

Any of the commands above will then call the configured model instead of the mock.

---

## The two browser consoles at a glance

| | Audit Console (step 3) | Operator Console (step 4) |
|---|---|---|
| File | `observability/streamlit_app.py` | `observability/operator_app.py` |
| Trust level | Shareable, read-only, **0-PII** | **Privileged**, in-boundary (may show raw) |
| Input | The demo's audit log + run manifest | Documents *you* upload |
| Use it to | Review/prove a run from logs | Upload + obfuscate your own document |
