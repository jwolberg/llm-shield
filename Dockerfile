# Reproducible environment for the RAG-Shield demo (P4-T4).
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
