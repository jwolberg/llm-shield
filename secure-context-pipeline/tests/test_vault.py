"""P1-T1: session vault — consistency, encryption, isolation, destruction."""
import itertools

import pytest

from vault.vault import SessionVault, VaultDestroyedError


def _counter_mint(prefix: str) -> "Callable[[], str]":  # noqa: F821 - test helper
    counter = itertools.count()
    return lambda: f"[{prefix}_{next(counter):04x}]"


async def test_same_value_same_surrogate_within_session() -> None:
    vault = SessionVault()
    mint = _counter_mint("TOK")
    first = await vault.obfuscate("John Smith", mint)
    second = await vault.obfuscate("John Smith", mint)
    assert first == second  # deterministic within session


async def test_distinct_values_get_distinct_surrogates() -> None:
    vault = SessionVault()
    mint = _counter_mint("TOK")
    assert await vault.obfuscate("John", mint) != await vault.obfuscate("Jane", mint)


async def test_restore_roundtrip() -> None:
    vault = SessionVault()
    surrogate = await vault.obfuscate("123-45-6789", _counter_mint("SSN"))
    assert await vault.restore(surrogate) == "123-45-6789"


async def test_restore_unknown_surrogate_returns_none() -> None:
    vault = SessionVault()
    assert await vault.restore("[UNKNOWN_0000]") is None


async def test_collision_triggers_remint() -> None:
    vault = SessionVault()
    first = await vault.obfuscate("value-1", lambda: "[DUP_0001]")
    seq = iter(["[DUP_0001]", "[DUP_0002]"])  # collide once, then unique
    second = await vault.obfuscate("value-2", lambda: next(seq))
    assert first == "[DUP_0001]"
    assert second == "[DUP_0002]"


async def test_cross_session_isolation() -> None:
    vault_a, vault_b = SessionVault(), SessionVault()
    surrogate_a = await vault_a.obfuscate("John Smith", _counter_mint("A"))
    assert await vault_b.restore(surrogate_a) is None


async def test_entries_are_encrypted_not_plaintext() -> None:
    vault = SessionVault()
    await vault.obfuscate("TopSecret", _counter_mint("TOK"))
    stored = b"".join(vault._ciphertext_by_surrogate.values())
    assert b"TopSecret" not in stored


async def test_destroy_is_fail_safe_and_irreversible() -> None:
    vault = SessionVault()
    surrogate = await vault.obfuscate("John", _counter_mint("TOK"))
    await vault.destroy()
    assert await vault.restore(surrogate) is None
    with pytest.raises(VaultDestroyedError):
        await vault.obfuscate("Jane", _counter_mint("TOK"))


async def test_find_leaks_reports_surrogate_for_present_raw_value() -> None:
    vault = SessionVault()
    surrogate = await vault.obfuscate("John Smith", _counter_mint("TOK"))
    assert await vault.find_leaks("please contact John Smith today") == [surrogate]
    assert await vault.find_leaks("only [TOK_0000] here") == []


async def test_corrupted_ciphertext_fails_safe_and_closed() -> None:
    # An undecryptable entry must not crash: restore fails safe (None) and the
    # pre-send guard fails closed (reports the surrogate so the send is blocked).
    vault = SessionVault()
    surrogate = await vault.obfuscate("John Smith", _counter_mint("TOK"))
    vault._ciphertext_by_surrogate[surrogate] = b"not-a-valid-fernet-token"
    assert await vault.restore(surrogate) is None
    assert await vault.find_leaks("anything") == [surrogate]


async def test_find_leaks_ignores_substring_of_longer_word() -> None:
    # A short raw value must not false-positive inside a longer word that merely
    # contains it ("lien" within "liens") — matches the engine's word-boundary
    # sweep, so the guard and the sweep agree.
    vault = SessionVault()
    await vault.obfuscate("lien", _counter_mint("TOK"))
    assert await vault.find_leaks("the liens were filed") == []  # substring, not a leak
    assert await vault.find_leaks("a lien was filed") != []  # standalone -> real leak


async def test_find_leaks_empty_after_destroy() -> None:
    vault = SessionVault()
    await vault.obfuscate("John Smith", _counter_mint("TOK"))
    await vault.destroy()
    assert await vault.find_leaks("John Smith") == []
