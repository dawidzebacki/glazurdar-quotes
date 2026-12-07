from contextlib import contextmanager
from typing import Any

from core.llm import ExtractionResult, FakeProvider
from core.llm.provider import Usage
from core.observability import NullTracer, TracedProvider, tracer_from_env


class _Gen:
    def __init__(self) -> None:
        self.updates: list[dict[str, Any]] = []

    def update(self, **kw: Any) -> None:
        self.updates.append(kw)


class _Tracer:
    enabled = True

    def __init__(self) -> None:
        self.gens: list[tuple[str, str, str, _Gen]] = []

    @contextmanager
    def generation(self, name: str, model: str, input_: str, prompt: str):  # type: ignore[no-untyped-def]
        g = _Gen()
        self.gens.append((name, model, prompt, g))
        yield g

    def callbacks(self) -> list[Any]:
        return []


class _Priced(FakeProvider):
    model = "claude-sonnet-5-5"

    def structured(self, system, user, schema):  # type: ignore[no-untyped-def]
        out = super().structured(system, user, schema)
        self.usage = Usage(
            calls=1,
            input_tokens=self.usage.input_tokens + 1000,
            output_tokens=self.usage.output_tokens + 200,
        )
        return out


def test_no_keys_means_no_tracing(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    assert isinstance(tracer_from_env(), NullTracer)


def test_generation_records_tokens_cost_and_prompt_version() -> None:
    t = _Tracer()
    p = TracedProvider(_Priced(lambda _: ExtractionResult()), t, "extract.v3")
    p.structured("sys", "tekst", ExtractionResult)
    name, model, prompt, gen = t.gens[0]
    assert (name, model, prompt) == ("ExtractionResult", "claude-sonnet-5-5", "extract.v3")
    upd = gen.updates[0]
    assert upd["usage_details"] == {"input": 1000, "output": 200}
    assert abs(upd["cost_details"]["total"] - (1000 * 2 + 200 * 10) / 1e6) < 1e-9


def test_local_model_has_tokens_but_no_cost() -> None:
    t = _Tracer()
    TracedProvider(FakeProvider(lambda _: ExtractionResult()), t, "extract.v3").structured(
        "s", "u", ExtractionResult
    )
    assert t.gens[0][3].updates[0]["cost_details"] is None
