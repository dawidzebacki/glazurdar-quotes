import logging
from types import SimpleNamespace
from typing import Any

import pytest

from core.llm import AnthropicProvider, ExtractionResult, LLMRefusalError
from core.llm.provider import PRICES_PER_MTOK, Usage


def _resp(stop: str, parsed: Any = None) -> SimpleNamespace:
    return SimpleNamespace(
        stop_reason=stop,
        parsed_output=parsed,
        stop_details=SimpleNamespace(category="general_harms"),
        usage=SimpleNamespace(input_tokens=100, output_tokens=20),
    )


class _Client:
    def __init__(self, responses: list[SimpleNamespace]) -> None:
        self.calls = 0
        self._responses = responses
        self.messages = SimpleNamespace(parse=self._parse)

    def _parse(self, **_: Any) -> SimpleNamespace:
        self.calls += 1
        return self._responses.pop(0)


def _provider(monkeypatch: pytest.MonkeyPatch, responses: list[SimpleNamespace]) -> tuple:  # type: ignore[type-arg]
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-not-a-real-key")
    p = AnthropicProvider()
    client = _Client(responses)
    p._client = client  # type: ignore[assignment]
    return p, client


def test_retry_once_then_success(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    ok = ExtractionResult()
    p, client = _provider(monkeypatch, [_resp("refusal"), _resp("end_turn", ok)])
    with caplog.at_level(logging.WARNING, logger="glazurdar.llm"):
        out = p.structured("sys", "Łazienka 4 m2", ExtractionResult)
    assert out == ok and client.calls == 2 and p.usage.retries == 1
    assert any("refusal" in r.message and "general_harms" in r.message for r in caplog.records)
    assert all("Łazienka" not in r.message for r in caplog.records)  # never log the text


def test_two_refusals_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    p, client = _provider(monkeypatch, [_resp("refusal"), _resp("refusal")])
    with pytest.raises(LLMRefusalError):
        p.structured("sys", "x", ExtractionResult)
    assert client.calls == 2  # exactly one retry, no loop


def test_default_model_and_cost() -> None:
    from core.llm import DEFAULT_MODEL

    assert DEFAULT_MODEL == "claude-sonnet-5-5"
    u = Usage(calls=1, input_tokens=1_000_000, output_tokens=1_000_000)
    assert u.cost_usd("claude-sonnet-5-5") == sum(PRICES_PER_MTOK["claude-sonnet-5-5"])
    assert u.cost_usd("unknown") is None
