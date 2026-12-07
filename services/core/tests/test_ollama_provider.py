import json
from typing import Any

import pytest

from core.llm import ExtractionResult, LLMOutputError, OllamaProvider


def _patch(monkeypatch: pytest.MonkeyPatch, outputs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    sent: list[dict[str, Any]] = []

    class _R:
        def __init__(self, o: dict[str, Any]) -> None:
            self._o = o

        def read(self) -> bytes:
            return json.dumps(self._o).encode()

        def __enter__(self) -> "_R":
            return self

        def __exit__(self, *a: object) -> None:
            return None

    def fake_urlopen(req: Any, timeout: float) -> _R:
        sent.append(json.loads(req.data))
        return _R(outputs.pop(0))

    monkeypatch.setattr("core.llm.provider.urllib.request.urlopen", fake_urlopen)
    return sent


def _out(content: str) -> dict[str, Any]:
    return {
        "message": {"content": content},
        "prompt_eval_count": 50,
        "eval_count": 10,
        "done_reason": "stop",
    }


def test_request_shape_and_usage(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _patch(monkeypatch, [_out('{"rooms": [], "scope": []}')])
    p = OllamaProvider("qwen3:8b-q4_K_M")
    out = p.structured("sys", "Łazienka", ExtractionResult)
    assert out == ExtractionResult()
    req = sent[0]
    assert req["options"]["temperature"] == 0.1 and req["stream"] is False
    assert req["format"]["type"] == "object" and req["think"] is False
    assert p.usage.input_tokens == 50 and p.usage.output_tokens == 10
    assert p.usage.cost_usd(p.model) is None  # local: no price table entry


def test_bielik_request_has_no_think_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _patch(monkeypatch, [_out("{}")])
    OllamaProvider("SpeakLeash/bielik-11b-v3.1-instruct:Q4_K_M").structured(
        "s", "u", ExtractionResult
    )
    assert "think" not in sent[0]


def test_bad_schema_retried_once_then_error(monkeypatch: pytest.MonkeyPatch) -> None:
    sent = _patch(monkeypatch, [_out("not json"), _out('{"rooms": 5}')])
    p = OllamaProvider("m")
    with pytest.raises(LLMOutputError):
        p.structured("s", "u", ExtractionResult)
    assert len(sent) == 2 and p.usage.retries == 1


def test_retry_recovers(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch(monkeypatch, [_out(""), _out("{}")])
    assert OllamaProvider("m").structured("s", "u", ExtractionResult) == ExtractionResult()


def test_pii_blocked_before_network(monkeypatch: pytest.MonkeyPatch) -> None:
    from core.privacy import PIILeakError

    sent = _patch(monkeypatch, [])
    with pytest.raises(PIILeakError):
        OllamaProvider("m").structured("s", "tel 601 222 333", ExtractionResult)
    assert not sent


def test_falls_back_to_prompt_mode_when_grammar_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error
    from email.message import Message
    from io import BytesIO

    sent: list[dict[str, Any]] = []
    calls = {"n": 0}

    class _R:
        def read(self) -> bytes:
            return json.dumps(_out('```json\n{"rooms": []}\n```')).encode()

        def __enter__(self) -> "_R":
            return self

        def __exit__(self, *a: object) -> None:
            return None

    def fake_urlopen(req: Any, timeout: float) -> _R:
        sent.append(json.loads(req.data))
        calls["n"] += 1
        if calls["n"] == 1:
            raise urllib.error.HTTPError(
                "u",
                400,
                "bad",
                Message(),
                BytesIO(b'{"error":"Failed to initialize samplers: x"}'),
            )
        return _R()

    monkeypatch.setattr("core.llm.provider.urllib.request.urlopen", fake_urlopen)
    p = OllamaProvider("m")
    out = p.structured("sys", "u", ExtractionResult)
    assert out == ExtractionResult()
    assert "format" in sent[0] and "format" not in sent[1]
    assert "schematem JSON" in sent[1]["messages"][0]["content"]
    assert p.notes and "prompt" in p.notes[0]
