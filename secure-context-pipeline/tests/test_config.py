"""P0-T3: entity catalog, strategy map, and settings."""
from core.models import Category, Strategy
from detection.config import ENTITY_CATALOG, REQUIRED_MINIMUM, EntityDefinition
from obfuscation.config import DEFAULT_STRATEGY, STRATEGY_BY_ENTITY, strategy_for
from settings import AppSettings


def test_required_minimum_present_in_catalog() -> None:
    names = {e.name for e in ENTITY_CATALOG}
    assert REQUIRED_MINIMUM <= names


def test_every_catalog_entity_has_explicit_strategy() -> None:
    for entity in ENTITY_CATALOG:
        assert entity.name in STRATEGY_BY_ENTITY


def test_strategy_values_are_valid() -> None:
    valid = {Strategy.TOKENIZE, Strategy.PSEUDONYMIZE, Strategy.GENERALIZE}
    for entity in ENTITY_CATALOG:
        assert strategy_for(entity.name) in valid


def test_diagnosis_is_tokenized() -> None:
    assert strategy_for("DIAGNOSIS") is Strategy.TOKENIZE


def test_name_is_pseudonymized() -> None:
    assert strategy_for("NAME") is Strategy.PSEUDONYMIZE


def test_unknown_entity_uses_default() -> None:
    assert strategy_for("PASSPORT_NUMBER") is DEFAULT_STRATEGY


def test_adding_entity_is_config_only() -> None:
    # A new entity definition needs no code changes elsewhere (extensibility NFR).
    new = EntityDefinition("PASSPORT_NUMBER", Category.PII)
    assert new.category is Category.PII
    assert strategy_for(new.name) is DEFAULT_STRATEGY


def test_settings_defaults(monkeypatch) -> None:
    env_vars = (
        "LLM_MODEL",
        "LLM_PROVIDER",
        "DETECTION_CONFIDENCE_THRESHOLD",
        "SESSION_TTL_SECONDS",
    )
    for var in env_vars:
        monkeypatch.delenv(var, raising=False)
    settings = AppSettings.from_env(load_dotenv_file=False)
    assert settings.llm_model == "gpt-5.4-nano"
    assert settings.llm_provider == "openai"
    assert settings.session_ttl_seconds == 3600
