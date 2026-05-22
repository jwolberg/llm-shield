"""P2-T3: de-obfuscation — exact tokens, pseudonyms, inflected/attached forms,
unknown-token fail-safe, and a full obfuscate->deobfuscate round-trip.
"""
import itertools

from core.models import TOKEN_RE, Category, EntitySpan
from deobfuscation.deobfuscator import UNKNOWN_TOKEN_MARKER, Deobfuscator
from obfuscation.engine.engine import ObfuscationEngine
from vault.vault import SessionVault


def _counter_mint(prefix: str):
    counter = itertools.count()
    return lambda: f"[PII_{prefix}_{next(counter):04x}]"


class FakeDetector:
    def __init__(self, entities: list[tuple[str, str, Category, float]]) -> None:
        self._entities = entities

    def detect(self, text: str) -> list[EntitySpan]:
        spans = []
        for value, entity_type, category, confidence in self._entities:
            start = text.find(value)
            while start != -1:
                spans.append(
                    EntitySpan(entity_type, category, start, start + len(value), value, confidence)
                )
                start = text.find(value, start + len(value))
        return spans


async def test_restores_exact_token() -> None:
    vault = SessionVault()
    token = await vault.obfuscate("574-22-1234", _counter_mint("SSN"))
    out = await Deobfuscator().restore(f"The number is {token}.", vault)
    assert out == "The number is 574-22-1234."


async def test_restores_pseudonym() -> None:
    vault = SessionVault()
    surrogate = await vault.obfuscate("Jane Doe", lambda: "Amanda Morgan")
    out = await Deobfuscator().restore(f"Contact {surrogate} now.", vault)
    assert out == "Contact Jane Doe now."


async def test_restores_attached_possessive_token() -> None:
    vault = SessionVault()
    token = await vault.obfuscate("Jane Doe", _counter_mint("NAME"))
    out = await Deobfuscator().restore(f"{token}'s file was updated.", vault)
    assert out == "Jane Doe's file was updated."


async def test_unknown_token_is_scrubbed_not_leaked() -> None:
    vault = SessionVault()
    out = await Deobfuscator().restore("Per [PII_NAME_dead], see notes.", vault)
    assert out == f"Per {UNKNOWN_TOKEN_MARKER}, see notes."
    assert TOKEN_RE.search(out) is None  # no token format reaches the user


async def test_tokenless_text_untouched() -> None:
    vault = SessionVault()
    await vault.obfuscate("Jane Doe", lambda: "Amanda Morgan")
    text = "Nothing here references any entity."
    assert await Deobfuscator().restore(text, vault) == text


async def test_mixed_known_and_unknown() -> None:
    vault = SessionVault()
    token = await vault.obfuscate("574-22-1234", _counter_mint("SSN"))
    out = await Deobfuscator().restore(f"{token} and [PII_NAME_beef]", vault)
    assert out == f"574-22-1234 and {UNKNOWN_TOKEN_MARKER}"


async def test_destroyed_vault_scrubs_all_tokens() -> None:
    vault = SessionVault()
    token = await vault.obfuscate("574-22-1234", _counter_mint("SSN"))
    await vault.destroy()  # mappings gone -> nothing restorable
    out = await Deobfuscator().restore(f"value {token}", vault)
    assert "574-22-1234" not in out
    assert TOKEN_RE.search(out) is None


async def test_restore_is_single_pass_no_cascade() -> None:
    # Regression: one surrogate restores to a raw value that equals ANOTHER
    # surrogate. A cascading loop of str.replace would restore it twice and leak
    # the second raw value into the output.
    vault = SessionVault()
    await vault.obfuscate("Bob", lambda: "Amanda Morgan")  # "Amanda Morgan" -> "Bob"
    await vault.obfuscate("SECRET_SSN", lambda: "Bob")  # "Bob" -> "SECRET_SSN"
    out = await Deobfuscator().restore("Contact Amanda Morgan today.", vault)
    assert out == "Contact Bob today."
    assert "SECRET_SSN" not in out


async def test_restore_respects_word_boundaries() -> None:
    # Regression: a short pseudonym must not be rewritten inside an unrelated word.
    vault = SessionVault()
    await vault.obfuscate("Real Person", lambda: "Sam")  # surrogate "Sam" -> "Real Person"
    out = await Deobfuscator().restore("The Samsung belongs to Sam.", vault)
    assert out == "The Samsung belongs to Real Person."


async def test_full_obfuscate_deobfuscate_roundtrip() -> None:
    vault = SessionVault()
    engine = ObfuscationEngine(
        FakeDetector(
            [
                ("574-22-1234", "SSN", Category.PII, 0.9),
                ("John Smith", "NAME", Category.PII, 0.9),
            ]
        ),
        vault,
    )
    original = "John Smith has SSN 574-22-1234, and John Smith is the contact."
    obfuscated = await engine.obfuscate(original)
    assert "574-22-1234" not in obfuscated.text and "John Smith" not in obfuscated.text
    restored = await Deobfuscator().restore(obfuscated.text, vault)
    assert restored == original
