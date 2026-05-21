"""Base class for obfuscation strategies (PRD §7.3).

A strategy turns a raw value into a replacement surrogate. Within-session
consistency and the token<->value mapping are the vault's responsibility; a
strategy only *generates* a surrogate. New strategy = new subclass, zero harness
change (challenge NFR / PRD §15).
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from core.models import Category


class ObfuscationStrategy(ABC):
    #: short identifier, e.g. "tokenize" / "pseudonymize"
    name: str

    @abstractmethod
    def generate(self, value: str, entity_type: str, category: Category) -> str:
        """Return the surrogate text to substitute for ``value``."""
        raise NotImplementedError
