"""Generalization strategy (PRD §7.3; docs/USE-CASES.md #1).

Produces a **generalized descriptor** that preserves reasoning context for the
LLM while hiding the exact value — "hide identity, preserve meaning":
- ``DOB`` → ``"a 46-year-old"`` (age, not the birth date)
- ``ADDRESS`` → ``"a residential address in Illinois"`` (region, not the street)

Unlike tokenize/pseudonymize, ``generate`` here returns only the *descriptor*;
the engine pairs it with a vault-backed token so the original value stays
**reversible** (descriptor + token, e.g. ``"a 46-year-old [PII_DOB_a3f2]"``).
The descriptor must contain **no part of the raw value** (0-PII).
"""
from __future__ import annotations

import re
from datetime import date

from core.models import Category
from obfuscation.strategies.base import ObfuscationStrategy

# US states + abbreviations, for ADDRESS → region.
_STATES = {
    "alabama": "Alabama", "alaska": "Alaska", "arizona": "Arizona", "arkansas": "Arkansas",
    "california": "California", "colorado": "Colorado", "connecticut": "Connecticut",
    "delaware": "Delaware", "florida": "Florida", "georgia": "Georgia", "hawaii": "Hawaii",
    "idaho": "Idaho", "illinois": "Illinois", "indiana": "Indiana", "iowa": "Iowa",
    "kansas": "Kansas", "kentucky": "Kentucky", "louisiana": "Louisiana", "maine": "Maine",
    "maryland": "Maryland", "massachusetts": "Massachusetts", "michigan": "Michigan",
    "minnesota": "Minnesota", "mississippi": "Mississippi", "missouri": "Missouri",
    "montana": "Montana", "nebraska": "Nebraska", "nevada": "Nevada", "ohio": "Ohio",
    "oklahoma": "Oklahoma", "oregon": "Oregon", "pennsylvania": "Pennsylvania",
    "tennessee": "Tennessee", "texas": "Texas", "utah": "Utah", "vermont": "Vermont",
    "virginia": "Virginia", "washington": "Washington", "wisconsin": "Wisconsin",
}
_STATE_ABBR = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa",
    "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland",
    "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "OH": "Ohio",
    "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WI": "Wisconsin",
}
_DATE_PATTERNS = (
    re.compile(r"\b(?P<y>19\d{2}|20\d{2})-(?P<m>\d{1,2})-(?P<d>\d{1,2})\b"),  # ISO
    re.compile(r"\b(?P<m>\d{1,2})/(?P<d>\d{1,2})/(?P<y>19\d{2}|20\d{2})\b"),  # MDY
)


class Generalization(ObfuscationStrategy):
    name = "generalize"

    def __init__(self, today: date | None = None) -> None:
        self._today = today or date.today()

    def generate(self, value: str, entity_type: str, category: Category) -> str:
        if entity_type == "DOB":
            return self._age_phrase(value)
        if entity_type == "ADDRESS":
            return self._region_phrase(value)
        return "a redacted value"  # safe generic; never echoes the raw value

    def _age_phrase(self, value: str) -> str:
        for pattern in _DATE_PATTERNS:
            match = pattern.search(value)
            if match:
                year = int(match.group("y"))
                month, day = int(match.group("m")), int(match.group("d"))
                had_birthday = (self._today.month, self._today.day) >= (month, day)
                age = self._today.year - year - (0 if had_birthday else 1)
                if 0 <= age <= 120:
                    return f"a {age}-year-old"
        return "an individual"  # unparseable → generic, no raw value

    def _region_phrase(self, value: str) -> str:
        lowered = value.lower()
        for needle, name in _STATES.items():
            if needle in lowered:
                return f"a residential address in {name}"
        for abbr, name in _STATE_ABBR.items():
            if re.search(rf"\b{abbr}\b", value):
                return f"a residential address in {name}"
        return "a residential address"
