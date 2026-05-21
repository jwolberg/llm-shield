"""P2-T1: LLM provider adapter — protocol conformance, mock, factory, parsing.

No test makes a network call or needs a live key.
"""
from types import SimpleNamespace

from core.protocols import LLMClientProtocol
from pipeline.llm_client import MockLLMClient, OpenAILLMClient, build_llm_client
from settings import AppSettings


def test_mock_implements_protocol() -> None:
    assert isinstance(MockLLMClient(), LLMClientProtocol)


async def test_mock_default_response_is_string() -> None:
    out = await MockLLMClient().complete("sys", "hello")
    assert isinstance(out, str) and "hello" in out


async def test_mock_uses_custom_responder() -> None:
    client = MockLLMClient(lambda system, user: f"{system}|{user}")
    assert await client.complete("S", "U") == "S|U"


def test_factory_returns_mock_without_key() -> None:
    settings = AppSettings(openai_api_key=None)
    assert isinstance(build_llm_client(settings), MockLLMClient)


def test_factory_returns_openai_with_key() -> None:
    # Constructing the OpenAI client does not perform any network I/O.
    settings = AppSettings(openai_api_key="sk-test", llm_model="gpt-5.4-nano")
    assert isinstance(build_llm_client(settings), OpenAILLMClient)


async def test_openai_client_parses_response_content() -> None:
    client = OpenAILLMClient(api_key="sk-test", model="gpt-5.4-nano")

    async def fake_create(*, model: str, messages: list) -> SimpleNamespace:
        assert model == "gpt-5.4-nano"
        assert messages[0]["role"] == "system" and messages[1]["role"] == "user"
        message = SimpleNamespace(content="restored answer")
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
    )
    assert await client.complete("system", "user") == "restored answer"


async def test_openai_client_handles_null_content() -> None:
    client = OpenAILLMClient(api_key="sk-test", model="m")

    async def fake_create(*, model: str, messages: list) -> SimpleNamespace:
        message = SimpleNamespace(content=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client._client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=fake_create))
    )
    assert await client.complete("system", "user") == ""
