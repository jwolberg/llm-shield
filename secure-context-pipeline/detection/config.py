"""Entity catalog (PRD §7.2).

Adding an entity type is a change *here only* — zero changes to obfuscation or
vault logic (extensibility NFR / challenge). Categories are the stable four;
entity-type names are data, not a hard-coded enum, so the catalog stays
config-driven.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.models import Category


@dataclass(frozen=True, slots=True)
class EntityDefinition:
    name: str
    category: Category
    min_confidence: float = 0.5
    enabled: bool = True


# Required minimum (authoritative — challenge.md R2 / PRD §7.2).
REQUIRED_MINIMUM: frozenset[str] = frozenset(
    {"NAME", "SSN", "DOB", "EMAIL", "PHONE", "MRN", "DIAGNOSIS", "ACCOUNT_NUMBER", "CASE_ID"}
)

# Extended catalog across all four categories (PRD §7.2).
ENTITY_CATALOG: tuple[EntityDefinition, ...] = (
    EntityDefinition("NAME", Category.PII),
    EntityDefinition("SSN", Category.PII),
    EntityDefinition("DOB", Category.PII),
    EntityDefinition("ADDRESS", Category.PII),
    EntityDefinition("EMAIL", Category.PII),
    EntityDefinition("PHONE", Category.PII),
    EntityDefinition("MRN", Category.PHI),
    EntityDefinition("DIAGNOSIS", Category.PHI),
    EntityDefinition("MEDICATION", Category.PHI),
    EntityDefinition("INSURANCE_ID", Category.PHI),
    EntityDefinition("LAB_RESULT", Category.PHI),
    EntityDefinition("CLIENT_IDENTITY", Category.LEGAL),
    EntityDefinition("CASE_ID", Category.LEGAL),
    EntityDefinition("SETTLEMENT_TERMS", Category.LEGAL),
    EntityDefinition("CASE_STRATEGY", Category.LEGAL),
    EntityDefinition("ACCOUNT_NUMBER", Category.FIN),
    EntityDefinition("TAX_ID", Category.FIN),
    EntityDefinition("TRANSACTION", Category.FIN),
)

CATALOG_BY_NAME: dict[str, EntityDefinition] = {e.name: e for e in ENTITY_CATALOG}


def category_for(entity_type: str) -> Category | None:
    definition = CATALOG_BY_NAME.get(entity_type)
    return definition.category if definition else None
