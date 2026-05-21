"""Strategy-per-entity map (PRD §7.3 — locked decision).

Tokenize identifiers with no semantic value to the model; pseudonymize entities
whose realistic shape aids LLM reasoning. ``DIAGNOSIS`` = tokenize (PRD §7.3
rationale: pseudonymizing to a different real diagnosis would make the model
reason about the wrong condition + high re-id risk).
"""
from __future__ import annotations

from core.models import Strategy

STRATEGY_BY_ENTITY: dict[str, Strategy] = {
    # PII
    "NAME": Strategy.PSEUDONYMIZE,
    "DOB": Strategy.PSEUDONYMIZE,
    "ADDRESS": Strategy.PSEUDONYMIZE,
    "EMAIL": Strategy.PSEUDONYMIZE,
    "PHONE": Strategy.PSEUDONYMIZE,
    "SSN": Strategy.TOKENIZE,
    # PHI
    "MRN": Strategy.TOKENIZE,
    "DIAGNOSIS": Strategy.TOKENIZE,
    "MEDICATION": Strategy.TOKENIZE,
    "INSURANCE_ID": Strategy.TOKENIZE,
    "LAB_RESULT": Strategy.TOKENIZE,
    # LEGAL
    "CLIENT_IDENTITY": Strategy.PSEUDONYMIZE,
    "CASE_ID": Strategy.TOKENIZE,
    "SETTLEMENT_TERMS": Strategy.TOKENIZE,
    "CASE_STRATEGY": Strategy.TOKENIZE,
    # FIN
    "ACCOUNT_NUMBER": Strategy.TOKENIZE,
    "TAX_ID": Strategy.TOKENIZE,
    "TRANSACTION": Strategy.TOKENIZE,
}

# Fail-safe default for unmapped/unknown entity types: an opaque token rather
# than risk leaking a realistic pseudonym (PRD §8).
DEFAULT_STRATEGY: Strategy = Strategy.TOKENIZE


def strategy_for(entity_type: str) -> Strategy:
    return STRATEGY_BY_ENTITY.get(entity_type, DEFAULT_STRATEGY)
