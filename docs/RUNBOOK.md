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
AUDIT_LOG_PATH=audit.jsonl python demo.py   # writes audit.jsonl + run_manifest.json
```

(Plain `python demo.py` stays fully in-memory and writes nothing.)

---

## 2. Run the automated test suite

193 tests, including the bundled PDF fixture, the 5 mandated scenarios, a
100-run zero-leakage check, and the performance benchmarks.

```bash
pytest                                           # full suite
pytest -q                                        # quieter
ruff check secure-context-pipeline demo.py       # lint
```

Useful subsets:

```bash
pytest secure-context-pipeline/tests/test_fixtures.py   # PDF fixture: extraction + coverage
pytest secure-context-pipeline/tests/test_leakage.py    # 100-run zero-leakage harness
pytest secure-context-pipeline/tests/test_perf.py       # the 4 performance benchmarks
```

> If `pytest`/`ruff` aren't on your PATH, use `python -m pytest` / `python -m ruff`.

---

## 3. View the results in a browser — the consoles (`streamlit_app.py`)

This is the **single entry point** for the browser UI. It opens the **Audit
Console** (shareable, read-only, **0-PII**): a left **sidebar** nav with six
sections — architecture, source document, flow, audit timeline, the redacted
document the LLM saw, and a round-trip verdict — reading only the files step 1
wrote, never raw values. The sidebar's **"✛ New Chat"** button opens the
**Operator Console** as an in-app page (step 4); selecting any section returns
to the audit view.

```bash
# 1) populate (same as step 1, with the env var):
AUDIT_LOG_PATH=audit.jsonl python demo.py
# 2) serve both consoles at http://localhost:8501:
AUDIT_LOG_PATH=audit.jsonl streamlit run \
  secure-context-pipeline/observability/streamlit_app.py
```

> Shows **"No run manifest found"**? You skipped the populate step, or started
> streamlit without `AUDIT_LOG_PATH`. (The Operator Console — "✛ New Chat" — works
> regardless; it doesn't read the manifest.)

---

## 4. Ask + obfuscate your own document — Operator Console (privileged)

The interactive, **in-boundary** console. Reach it from the Audit Console sidebar
via **"✛ New Chat"** (no separate command) — or run it on its own:

```bash
streamlit run secure-context-pipeline/observability/operator_app.py
```

It comes **preloaded with the sample `clinic_legal_record.pdf`** so you can try it
immediately. In the browser:
1. Pick a **persona** — *Physician Q&A* / *Legal Q&A* / *FA Q&A*. The question box
   shows a matching sample question as its placeholder (type your own, or tap a chip
   below); sending an empty box uses that placeholder question.
2. Choose a document under **File Search** (the sample is already there; **Upload
   new files** adds your own `.pdf` / `.docx` / `.txt`, text-extracted + encrypted
   at rest).
3. Click the dark **send** button to obfuscate → call the LLM → restore, and see the
   original (highlighted), the 0-PII payload, the restored answer, and the audit.

Because it handles raw data it may display raw values. Architecturally it stays a
**separate, privileged surface** (PRD §7.9) that can be deployed on its own image;
the in-app "✛ New Chat" merges it into the audit app as a single-process **demo**
convenience. Uploaded documents persist **in memory for the running session only**.

---

## 5. One command, reproducible (Docker)

Builds a pinned environment, runs the demo, and serves the Audit Console.

```bash
docker-compose up
```

- Runs `python demo.py` against the bundled PDF.
- Serves the **Audit Console** (step 3) at **http://localhost:8501** — refresh once
  the demo run finishes writing the store.
- The console image (`Dockerfile.streamlit`) is **dependency-light** (no detection/
  crypto stack), so the sidebar's **"✛ New Chat"** shows a *"not available in this
  deployment"* notice there. For the Operator Console, use the local run (step 3/4),
  which has the full stack from step 0.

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

Both run from one app now (step 3); the Operator opens via **"✛ New Chat"**.

| | Audit Console (step 3) | Operator Console (step 4) |
|---|---|---|
| Entry | `streamlit_app.py` — default view | **"✛ New Chat"** in the Audit sidebar, or `operator_app.py` standalone |
| Trust level | Shareable, read-only, **0-PII** | **Privileged**, in-boundary (may show raw) |
| Input | The demo's audit log + run manifest | The preloaded sample, or documents *you* upload |
| Use it to | Review/prove a run from logs | Ask questions / obfuscate your own document |
