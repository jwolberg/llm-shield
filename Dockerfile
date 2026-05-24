# CLI DEMO image — runs demo.py end-to-end as a batch job (P4-T4), used by the
# `docker-compose up` `demo` service. This is NOT a served console and NOT the
# Cloud Run deploy target. Three images, three jobs (see docs/DEPLOY.md):
#   Dockerfile            → demo.py            (this file — batch CLI, no UI)
#   Dockerfile.operator   → streamlit_app.py   (full stack — the production deploy)
#   Dockerfile.streamlit  → streamlit_app.py   (light — audit-only console)
FROM python:3.11-slim

WORKDIR /app

# Install pinned dependencies first (cached unless requirements change), then the
# spaCy model the Presidio detector relies on.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m spacy download en_core_web_sm

# Application source. demo.py puts secure-context-pipeline on sys.path itself.
COPY secure-context-pipeline ./secure-context-pipeline
COPY demo.py pyproject.toml ./

CMD ["python", "demo.py"]
