"""Pseudonymization strategy (PRD §7.3).

Replaces a value with a realistic, type-preserving synthetic surrogate (a fake
name stays a plausible name) so the LLM can still reason. The surrogate is not
derived from the original value; within-session consistency is the vault's job.
"""
from __future__ import annotations

from collections.abc import Callable

from faker import Faker

from core.models import Category
from obfuscation.strategies.base import ObfuscationStrategy


class Pseudonymization(ObfuscationStrategy):
    name = "pseudonymize"

    # entity_type -> generator(faker) -> surrogate
    _GENERATORS: dict[str, Callable[[Faker], str]] = {
        "NAME": lambda f: f.name(),
        "CLIENT_IDENTITY": lambda f: f.name(),
        "DOB": lambda f: f.date_of_birth().isoformat(),
        "ADDRESS": lambda f: f.address().replace("\n", ", "),
        "EMAIL": lambda f: f.email(),
        "PHONE": lambda f: f.phone_number(),
    }

    def __init__(self, seed: int | None = None) -> None:
        self._faker = Faker()
        if seed is not None:
            self._faker.seed_instance(seed)

    def generate(self, value: str, entity_type: str, category: Category) -> str:
        generator = self._GENERATORS.get(entity_type)
        if generator is not None:
            return generator(self._faker)
        return self._faker.word()  # type-agnostic fallback
