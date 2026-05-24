# DEPLOY — RAG-Shield on Google Cloud Run (development)

How to deploy RAG-Shield to **Google Cloud Run** for a development environment.
For running locally (or via `docker-compose`), see [RUNBOOK.md](RUNBOOK.md) — this
document is only about the cloud deploy.

> ⚠️ **Read this first — trust boundary.** This guide deploys the **merged
> RAG-Shield console** (`streamlit_app.py`). It opens on the read-only audit view,
> but its sidebar **"✛ New Chat"** opens the **privileged Operator Console** — an
> in-boundary surface that ingests raw documents and **may display raw PII/PHI**
> (View B). Because the privileged surface is one click away, treat the **whole
> service as privileged**: deploy it `--no-allow-unauthenticated` by default and
> grant access only to specific identities (§5 A/B). It must **never** be public
> when it holds **real client data** — treat that as a breach. (The full-stack
> image merges the two surfaces into one process for demo convenience — a
> deliberate departure from the architecture rule that keeps them separate (ARCH
> §7.9); the dependency-light, audit-only deploy in
> [§7](#7-optional-audit-console-view-a) preserves that separation.) The one
> sanctioned public exception is a **self-supplied demo sandbox** — reviewers' own
> throwaway data, nothing persisted — covered in [§5C](#5-reach-the-console).

---

## What gets deployed

| Service | Source | Trust level | Cloud Run access |
|---|---|---|---|
| **Merged console** (primary) | `observability/streamlit_app.py` via `Dockerfile.operator` (full stack) | **Privileged** — audit view + Operator (raw docs, may show raw values) via "✛ New Chat" | **Authenticated** by default; public only for a self-supplied demo ([§5C](#5-reach-the-console)) |
| Audit-only console (optional) | `observability/streamlit_app.py` via `Dockerfile.streamlit` (light) | Shareable, read-only, **0-PII** ("✛ New Chat" → "not available") | Authenticated (recommended even in dev) |

Both rows run the **same** `streamlit_app.py`; the only difference is the image.
The full-stack image (`Dockerfile.operator`) carries the detection/crypto/pipeline
deps, so "✛ New Chat" opens a working Operator Console. The light image
(`Dockerfile.streamlit`) omits them, so it serves the audit view only and "✛ New
Chat" degrades to a clear "not available in this deployment" notice.

The CLI demo (`Dockerfile` → `demo.py`) is a batch job, not a served surface; it
isn't a Cloud Run deployment target (run it locally or as a Cloud Run **Job** if
you want it in-cloud — out of scope here).

This guide focuses on the **merged console** (full-stack image): it is
self-contained — all state (document store, vault, audit) is in-memory, so it
needs no shared volume and generates everything live when you use the Operator via
"✛ New Chat". The dependency-light, audit-only deploy is an optional add-on with
an important data caveat (see [§7](#7-optional-audit-console-view-a)).

---

## 1. Prerequisites

- The [`gcloud` CLI](https://cloud.google.com/sdk/docs/install), authenticated:
  `gcloud auth login` (run this yourself in your terminal — e.g. type
  `! gcloud auth login` in this session).
- A GCP project with billing enabled.
- IAM to deploy Cloud Run + push to Artifact Registry (`roles/run.admin`,
  `roles/artifactregistry.admin`, `roles/iam.serviceAccountUser`).

Set shared variables (adjust to taste):

```bash
export PROJECT_ID="rag-shield"
export REGION="us-central1"
export REPO="rag-shield"               
export AR="$REGION-docker.pkg.dev/$PROJECT_ID/$REPO"

gcloud config set project "$PROJECT_ID"
```

Enable the APIs and create the image repo (one-time):

```bash
gcloud services enable run.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com \
  secretmanager.googleapis.com

gcloud artifacts repositories create "$REPO" \
  --repository-format=docker --location="$REGION" \
  --description="RAG-Shield images"
```

---

## 2. Secrets (OPENAI_API_KEY)

The LLM key is **optional** — without it the app uses the offline mock LLM and the
full round-trip still works. To call a real model, store the key in Secret Manager
(never bake it into the image or pass it on the command line):

```bash
printf 'sk-...' | gcloud secrets create openai-api-key --data-file=-
# rotate later with: printf 'sk-...' | gcloud secrets versions add openai-api-key --data-file=-
```

Grant the Cloud Run runtime service account access (default compute SA shown; use
a dedicated SA in anything beyond dev):

```bash
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
gcloud secrets add-iam-policy-binding openai-api-key \
  --member="serviceAccount:${PROJECT_NUMBER}-compute@developer.gserviceaccount.com" \
  --role="roles/secretmanager.secretAccessor"
```

---

## 3. Build & push the console image

`Dockerfile.operator` builds the full-stack image that serves the merged console
(audit view + Operator via "✛ New Chat"). Both `gcloud run deploy --source` and
`gcloud builds submit --tag` only use the default `Dockerfile`, so the named
`Dockerfile.operator` must be built explicitly. The image and service are still
named `operator-console` — the service carries the privileged Operator surface.

The image also **bakes a committed 0-PII sample run** (`sample-run/`) into `/data`
and sets `AUDIT_LOG_PATH`, so the audit view opens on a populated timeline instead
of "No run manifest found." Refresh the fixture with the configured model (writes
both files in place): `AUDIT_LOG_PATH=sample-run/audit.jsonl python demo.py`, then
rebuild.

**Option A — local Docker (simplest):**

```bash
gcloud auth configure-docker "$REGION-docker.pkg.dev"
docker build -f Dockerfile.operator -t "$AR/operator-console:latest" .
docker push "$AR/operator-console:latest"
```

**Option B — Cloud Build (no local Docker).** Save this as `cloudbuild.operator.yaml`:

```yaml
steps:
  - name: gcr.io/cloud-builders/docker
    args: ["build", "-f", "Dockerfile.operator", "-t", "${_IMAGE}", "."]
images: ["${_IMAGE}"]
```

then:

```bash
gcloud builds submit --config=cloudbuild.operator.yaml \
  --substitutions=_IMAGE="$AR/operator-console:latest" .
```

The image is large-ish (Presidio + spaCy model); the first build takes a few
minutes.

---

## 4. Deploy the console

```bash
gcloud run deploy operator-console \
  --image="$AR/operator-console:latest" \
  --region="$REGION" \
  --no-allow-unauthenticated \
  --port=8080 \
  --cpu=2 --memory=2Gi --cpu-boost \
  --min-instances=1 --max-instances=1 \
  --session-affinity \
  --timeout=3600 \
  --set-env-vars=LLM_PROVIDER=openai,LLM_MODEL=gpt-5.4-nano,DETECTION_CONFIDENCE_THRESHOLD=0.5,SESSION_TTL_SECONDS=3600 \
  --set-secrets=OPENAI_API_KEY=openai-api-key:latest
```

Why these flags:

- **`--no-allow-unauthenticated`** — privileged surface; gate it behind IAM. **Do
  not change this.**
- **`--cpu=2 --memory=2Gi --cpu-boost`** — Presidio + the spaCy model are
  memory-hungry and slow to load; CPU boost shortens cold-start.
- **`--min-instances=1 --max-instances=1` + `--session-affinity`** — the document
  store and vault live **in memory in one process**. A single pinned instance keeps
  a session's uploaded docs reachable; affinity keeps a browser on that instance.
  More than one instance would scatter in-memory state and lose uploads
  mid-session.
- **`--timeout=3600`** — Streamlit holds a long-lived WebSocket; the max request
  timeout keeps the session from being cut.
- **`--set-secrets`** — injects `OPENAI_API_KEY` from Secret Manager as an env var.
  Omit this flag to run on the offline mock LLM.

> **Heads-up on `LLM_MODEL`:** `gpt-5.4-nano` is the project default. If the key
> you stored can't access it, live calls fail (the console surfaces the provider
> error and sends nothing) — change `LLM_MODEL` to a model your key can access, or
> omit `--set-secrets` to use the mock.

---

## 5. Reach the console

By default the service is **authenticated-only** (no public URL). Keep it that way
for team/dev access — options **A** and **B**. To make it a **reviewer-facing
public demo**, see **C**.

The app opens on the read-only **audit view**, populated by the baked 0-PII sample
run shipped in the image ([§3](#3-build--push-the-console-image)); click the sidebar
**"✛ New Chat"** to use the **Operator Console** (upload + obfuscate), which works
regardless — it doesn't read the manifest. (A light-image deploy without the baked
sample shows "No run manifest found" instead — see [§7](#7-optional-audit-console-view-a).)

**A. Local authenticated proxy (simplest for dev):**

```bash
gcloud beta run services proxy operator-console --region="$REGION" --port=8080
# then open http://localhost:8080  (proxy injects your identity token)
```

> `proxy` is in the `beta` track — the first run offers to install the beta
> component (accept), or run `gcloud components install beta` first. Opening the
> service's own `*.run.app` URL in a browser returns **403 Forbidden** by design:
> the service is auth-only, and the proxy is what attaches your identity token.

**B. Grant a teammate invoke access** (they still need an identity token):

```bash
gcloud run services add-iam-policy-binding operator-console --region="$REGION" \
  --member="user:teammate@example.com" --role="roles/run.invoker"
```

For a browser-facing authenticated UI for a team, front it with
[Identity-Aware Proxy](https://cloud.google.com/iap) — beyond this dev guide.

**C. Public demo URL (reviewers).** ⚠️ This makes the privileged console reachable
by **anyone with the link**. Only acceptable as a **demo sandbox**: reviewers
upload their *own* throwaway documents, each browser session gets its own
in-memory store (Streamlit isolates `session_state` per session), and nothing
persists. **Never put real client PII into a public instance.** Note the deployed
`OPENAI_API_KEY` means visitors can spend on your key — set a billing budget; the
`--max-instances=1` cap bounds the blast radius (or omit the key to fall back to
the offline mock).

```bash
# make the already-deployed service public:
gcloud run services add-iam-policy-binding operator-console --region="$REGION" \
  --member="allUsers" --role="roles/run.invoker"

# print the public URL to share with reviewers:
gcloud run services describe operator-console --region="$REGION" \
  --format='value(status.url)'
```

Deploying from scratch instead? Swap `--no-allow-unauthenticated` for
`--allow-unauthenticated` in §4. If the `allUsers` binding is rejected by an org
policy (Domain Restricted Sharing / `iam.allowedPolicyMemberDomains`), relax that
constraint on the project, or use IAP.

---

## 6. Updating / redeploying

**Code change** — rebuild, push, and roll a new revision (reusing §3 Option A):

```bash
docker build -f Dockerfile.operator -t "$AR/operator-console:latest" .
docker push "$AR/operator-console:latest"
gcloud run deploy operator-console --image="$AR/operator-console:latest" --region="$REGION"
```

You don't re-pass the §4 flags: Cloud Run keeps the prior service config (auth,
CPU/memory, instances, env vars, secrets) across redeploys — pass only what you
want to change. `gcloud run deploy` resolves `:latest` to the image digest at
deploy time, so a re-pushed `:latest` always rolls a new revision. For traceable
rollbacks, tag by commit instead:
`-t "$AR/operator-console:$(git rev-parse --short HEAD)"`.

**Config-only change** (model, scale, a secret) — no rebuild needed:

```bash
gcloud run services update operator-console --region="$REGION" \
  --update-env-vars=LLM_MODEL=gpt-4o-mini   # or --update-secrets=OPENAI_API_KEY=openai-api-key:latest
```

> Every redeploy starts a fresh revision and tears down the old instance, so the
> Operator Console's **in-memory uploaded documents are lost** on each rollout
> (§9). Don't redeploy mid-session.

---

## 7. (Optional) Audit-only console (View A, dependency-light)

This is the **same `streamlit_app.py`** built on the **light** `Dockerfile.streamlit`
image (streamlit + rich, no detection/crypto stack). It serves the shareable,
read-only, 0-PII audit view and **preserves the trust-boundary separation**: "✛
New Chat" can't run the Operator here — it shows a "not available in this
deployment" notice — so this surface stays safe to share. Deploy it instead of (or
alongside) the full-stack service in §4 when you want an audit-only, lower-risk URL.

It only renders data it finds in `AUDIT_LOG_PATH` / `RUN_MANIFEST_PATH`. On Cloud
Run there is no shared volume with a writer, so out of the box it shows **"No run
manifest found."** Choose one:

- **Bake a sample run into the image** (good enough for a demo): in a custom build,
  run `AUDIT_LOG_PATH=/data/audit.jsonl python demo.py` and copy `/data` into the
  image, then point the env vars at it.
- **Mount a Cloud Storage bucket** (gen2 volume mounts) that the operator/demo
  writes to and the audit console reads — keeps the two services decoupled, as
  designed.

Deploy (the existing `Dockerfile.streamlit` already listens on 8501):

```bash
gcloud builds submit -t "$AR/audit-console:latest" -f Dockerfile.streamlit .
gcloud run deploy audit-console \
  --image="$AR/audit-console:latest" --region="$REGION" \
  --no-allow-unauthenticated --port=8501 \
  --cpu=1 --memory=512Mi --timeout=3600 --session-affinity \
  --set-env-vars=AUDIT_LOG_PATH=/data/audit.jsonl,RUN_MANIFEST_PATH=/data/run_manifest.json
```

---

## 8. Configuration reference

| Env var | Default | Notes |
|---|---|---|
| `OPENAI_API_KEY` | _(unset)_ | Unset → offline mock LLM. Inject via Secret Manager. |
| `LLM_PROVIDER` | `openai` | Provider adapter selector. |
| `LLM_MODEL` | `gpt-5.4-nano` | Must be a model the key can access. |
| `DETECTION_CONFIDENCE_THRESHOLD` | `0.5` | Presidio detection threshold. |
| `SESSION_TTL_SECONDS` | `3600` | Session vault TTL. |
| `AUDIT_LOG_PATH` | _(unset)_ | Audit Console only — JSONL audit log path. |
| `RUN_MANIFEST_PATH` | _(unset)_ | Audit Console only — 0-PII run manifest path. |

---

## 9. Limitations & production gaps (dev deploy)

This is a **development** deploy of a prototype. Before anything beyond dev:

- **State is in-memory and ephemeral.** Uploaded documents, the session vault, and
  the audit log live in one process and are lost on restart/redeploy/scale. The
  single-instance pinning above is a dev workaround, not HA. A production deploy
  needs a persistent encrypted store (the code notes a SQLCipher/encrypted-file
  backend reuses the same envelope shape) and a shared, durable audit sink.
- **Mock KMS.** Keys are generated in-process (`MockKMS`). Production should wrap
  data keys with **Cloud KMS** (the envelope-encryption shape already matches).
- **No horizontal scaling** while the store is in-memory — `max-instances=1` is a
  correctness constraint, not just a cost choice.
- **Auth.** `--no-allow-unauthenticated` gates the network; it is not app-level
  multi-tenant authz (the app uses a single `operator` user). Keep access lists
  tight.

---

## 10. Teardown

```bash
gcloud run services delete operator-console --region="$REGION"
gcloud run services delete audit-console   --region="$REGION"   # if deployed
gcloud artifacts repositories delete "$REPO" --location="$REGION"
gcloud secrets delete openai-api-key
```
