"""Tokenization strategy (PRD §7.3).

Replaces a value with an opaque typed token ``[CATEGORY_ENTITYTYPE_rid]``. The
``rid`` is a CSPRNG hex string and is **never derived from the value** — that is
the security property that makes tokens meaningless without the vault and safe
across sessions (PRD §7.3 token-generation rule).
"""
from __future__ import annotations

import secrets

from core.models import Category, Token
from obfuscation.strategies.base import ObfuscationStrategy


class Tokenization(ObfuscationStrategy):
    name = "tokenize"

    def __init__(self, rid_bytes: int = 2) -> None:
        self._rid_bytes = rid_bytes

    def generate(self, value: str, entity_type: str, category: Category) -> str:
        # `value` is intentionally unused: the token must not encode it.
        rid = secrets.token_hex(self._rid_bytes)
        return Token(category=category, entity_type=entity_type, rid=rid).render()
