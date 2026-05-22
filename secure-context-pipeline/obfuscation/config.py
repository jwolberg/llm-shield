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
    "DOB": Strategy.GENERALIZE,  # -> "a 46-year-old" + reversible token (USE-CASES.md #1)
    "ADDRESS": Strategy.GENERALIZE,  # -> "a residential address in <state>" + token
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

# Entity types intentionally left VISIBLE — not obfuscated. The principle is
# "hide identity, keep facts": a bare clinical/financial fact (e.g. a diagnosis)
# is the meaning the LLM needs and isn't uniquely identifying on its own, whereas
# names/SSNs/MRNs are. Default is **empty** (obfuscate everything — conservative,
# matches HIPAA's treatment of diagnoses as PHI); a deployment's compliance owner
# may add e.g. {"DIAGNOSIS", "MEDICATION", "LAB_RESULT"}. See docs/USE-CASES.md #2.
# Note: pseudonymizing a diagnosis is unsafe (it would change the condition), so
# the real choice per fact-type is tokenize (hide) vs. visible (keep).
VISIBLE_ENTITY_TYPES: frozenset[str] = frozenset()


def strategy_for(entity_type: str) -> Strategy:
    return STRATEGY_BY_ENTITY.get(entity_type, DEFAULT_STRATEGY)


def is_visible(entity_type: str) -> bool:
    return entity_type in VISIBLE_ENTITY_TYPES
