"""P1-T3: obfuscation strategies (tokenization + pseudonymization)."""
from core.models import TOKEN_RE, Category
from obfuscation.strategies.base import ObfuscationStrategy
from obfuscation.strategies.pseudonymization import Pseudonymization
from obfuscation.strategies.tokenization import Tokenization


def test_strategies_subclass_base() -> None:
    assert issubclass(Tokenization, ObfuscationStrategy)
    assert issubclass(Pseudonymization, ObfuscationStrategy)


def test_tokenize_format_matches_token_re() -> None:
    out = Tokenization().generate("John Smith", "NAME", Category.PII)
    assert TOKEN_RE.fullmatch(out)
    assert out.startswith("[PII_NAME_")


def test_tokenize_multiword_entity_type() -> None:
    out = Tokenization().generate("123456", "ACCOUNT_NUMBER", Category.FIN)
    assert out.startswith("[FIN_ACCOUNT_NUMBER_")
    assert TOKEN_RE.fullmatch(out)


def test_tokenize_not_derived_from_value() -> None:
    a = Tokenization().generate("John", "NAME", Category.PII)
    b = Tokenization().generate("John", "NAME", Category.PII)
    assert a != b  # random rid, not a hash of the value


def test_pseudonymize_name_is_plausible_and_changed() -> None:
    out = Pseudonymization(seed=1).generate("John Smith", "NAME", Category.PII)
    assert out and out != "John Smith"
    assert not any(ch.isdigit() for ch in out)


def test_pseudonymize_email_has_at_sign() -> None:
    assert "@" in Pseudonymization(seed=1).generate("a@b.com", "EMAIL", Category.PII)


def test_pseudonymize_does_not_leak_original() -> None:
    out = Pseudonymization(seed=1).generate("123-45-6789", "PHONE", Category.PII)
    assert "123-45-6789" not in out
