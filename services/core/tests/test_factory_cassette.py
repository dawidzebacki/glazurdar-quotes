import json
from pathlib import Path

import pytest

from core.llm import (
    AnthropicProvider,
    CassetteMiss,
    ExtractionResult,
    FakeProvider,
    OllamaProvider,
    RecordingProvider,
    ReplayProvider,
    provider_from_env,
)


def test_default_is_local_qwen_without_thinking() -> None:
    p = provider_from_env(env={})
    assert isinstance(p, OllamaProvider) and p.model == "qwen3:8b"
    assert p.notes == ["thinking: off"]


def test_front_overrides_without_mixing_models() -> None:
    env = {
        "LLM_PROVIDER": "ollama",
        "LLM_MODEL": "qwen3:8b",
        "TOOL_LLM_PROVIDER": "anthropic",
    }
    tool = provider_from_env("tool", env)
    assert isinstance(tool, AnthropicProvider) and tool.model == "claude-sonnet-5-5"
    dev = provider_from_env("default", env)
    assert isinstance(dev, OllamaProvider)
    # a front with no own pair falls back to the default pair
    assert provider_from_env("form", env).model == "qwen3:8b"


def test_groq_is_not_available_before_phase_8() -> None:
    with pytest.raises(NotImplementedError):
        provider_from_env(env={"LLM_PROVIDER": "groq"})
    with pytest.raises(ValueError):
        provider_from_env(env={"LLM_PROVIDER": "nope"})
    with pytest.raises(ValueError):
        provider_from_env("bogus", {})


def test_record_then_replay_without_a_model(tmp_path: Path) -> None:
    path = tmp_path / "c.json"
    ans = ExtractionResult.model_validate({"rooms": [{"name": "l"}], "scope": []})
    rec = RecordingProvider(FakeProvider(lambda _: ans), path)
    assert rec.structured("sys", "Łazienka", ExtractionResult) == ans
    assert "_model" in json.loads(path.read_text(encoding="utf-8"))
    rep = ReplayProvider(path)
    assert rep.structured("sys", "Łazienka", ExtractionResult) == ans
    with pytest.raises(CassetteMiss):  # changed text or prompt is a miss, never a stale answer
        rep.structured("sys v2", "Łazienka", ExtractionResult)
    with pytest.raises(CassetteMiss):
        rep.structured("sys", "Kuchnia", ExtractionResult)


def test_failed_calls_are_recorded_and_replayed(tmp_path: Path) -> None:
    from core.llm import LLMOutputError

    def boom(_: str) -> ExtractionResult:
        raise LLMOutputError("bad json after 2 attempts")

    path = tmp_path / "c.json"
    with pytest.raises(LLMOutputError):
        RecordingProvider(FakeProvider(boom), path).structured("s", "u", ExtractionResult)
    with pytest.raises(LLMOutputError, match="recorded failure"):
        ReplayProvider(path).structured("s", "u", ExtractionResult)


def test_ollama_host_from_env() -> None:
    p = provider_from_env(env={"OLLAMA_HOST": "http://host.docker.internal:11434"})
    assert isinstance(p, OllamaProvider)
    assert p._url == "http://host.docker.internal:11434/api/chat"
