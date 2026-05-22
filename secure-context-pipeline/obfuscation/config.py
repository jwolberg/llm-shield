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
# "hide identity, keep facts": clinical facts (diagnosis, medication, lab result)
# are the meaning the LLM needs and are NOT among HIPAA's 18 Safe Harbor
# identifiers (45 CFR §164.514(b)). Once identity is removed they are
# de-identified, so tokenizing them only destroys reasoning value for ~zero
# re-identification gain. The default therefore keeps clinical facts visible
# while every identifier (NAME/DOB/MRN/SSN/ADDRESS/EMAIL/PHONE/account/case ids)
# stays obfuscated — realizing "useful for reasoning, useless for re-identification"
# (Phase 9; docs/USE-CASES.md #2). Identifiers embedded in clinical narrative are
# still detected and obfuscated; only the clinical *term* is left in place.
#
# Caveats a deployment's compliance owner may act on (this set is config):
#   - rare condition + age/region can still re-identify (Safe Harbor "no actual
#     knowledge") — tokenize ultra-rare diagnoses if so;
#   - 42 CFR Part 2 (substance use) and HIV / behavioral-health carry heightened
#     protection — a cautious deployment may keep those tokenized.
# Pseudonymizing a clinical fact is never appropriate (it would assert a *wrong*
# condition); the per-type choice is tokenize (hide) vs. visible (keep).
VISIBLE_ENTITY_TYPES: frozenset[str] = frozenset({"DIAGNOSIS", "MEDICATION", "LAB_RESULT"})


def strategy_for(entity_type: str) -> Strategy:
    return STRATEGY_BY_ENTITY.get(entity_type, DEFAULT_STRATEGY)


def is_visible(entity_type: str) -> bool:
    return entity_type in VISIBLE_ENTITY_TYPES
