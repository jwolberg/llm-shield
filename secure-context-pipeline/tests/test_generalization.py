"""P8-T3: GENERALIZE strategy — DOB->age, ADDRESS->region, never echoes raw value."""
from datetime import date

from core.models import Category
from obfuscation.strategies.generalization import Generalization

G = Generalization(today=date(2026, 5, 21))


def test_dob_to_age_across_formats() -> None:
    assert G.generate("03/14/1979", "DOB", Category.PII) == "a 47-year-old"
    assert G.generate("1979-03-14", "DOB", Category.PII) == "a 47-year-old"


def test_dob_unparseable_falls_back_safely() -> None:
    assert G.generate("sometime last year", "DOB", Category.PII) == "an individual"


def test_dob_descriptor_has_no_part_of_the_raw_value() -> None:
    out = G.generate("03/14/1979", "DOB", Category.PII)
    assert "1979" not in out and "03" not in out and "14" not in out


def test_address_to_region_by_abbrev_and_name() -> None:
    assert (
        G.generate("2842 N. Broadway St, Chicago, IL 60657", "ADDRESS", Category.PII)
        == "a residential address in Illinois"
    )
    assert (
        G.generate("123 Main St, Austin, Texas", "ADDRESS", Category.PII)
        == "a residential address in Texas"
    )


def test_address_descriptor_has_no_street() -> None:
    out = G.generate("2842 N. Broadway St, Chicago, IL 60657", "ADDRESS", Category.PII)
    assert "2842" not in out and "Broadway" not in out


def test_address_without_known_state_is_generic() -> None:
    assert G.generate("10 Downing St, London", "ADDRESS", Category.PII) == "a residential address"
