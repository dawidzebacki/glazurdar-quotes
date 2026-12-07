"""Tracing and cost. Langfuse (EU cloud by default) when keys are set, otherwise nothing.

Only redacted text is ever sent (the LLM wrapper receives redacted text only). Prompt versions
are the file names under core/llm/prompts, passed as metadata. Files stay the source of truth.
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from core.llm.provider import LLMProvider, Usage

T = TypeVar("T", bound=BaseModel)


class Tracer(Protocol):
    enabled: bool

    def generation(self, name: str, model: str, input_: str, prompt: str) -> Any: ...

    def callbacks(self) -> list[Any]: ...


class NullTracer:
    enabled = False

    @contextmanager
    def generation(self, name: str, model: str, input_: str, prompt: str) -> Iterator[None]:
        yield None

    def callbacks(self) -> list[Any]:
        return []


class LangfuseTracer:
    """Needs LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY. Host defaults to the EU cloud."""

    enabled = True

    def __init__(self) -> None:
        from langfuse import get_client

        self._client = get_client()

    @contextmanager
    def generation(self, name: str, model: str, input_: str, prompt: str) -> Iterator[Any]:
        with self._client.start_as_current_observation(
            name=name,
            as_type="generation",
            model=model,
            input=input_,
            metadata={"prompt": prompt},
        ) as gen:
            yield gen

    def callbacks(self) -> list[Any]:
        from langfuse.langchain import CallbackHandler

        return [CallbackHandler()]

    def flush(self) -> None:
        self._client.flush()


def tracer_from_env() -> Tracer:
    if os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY"):
        return LangfuseTracer()
    return NullTracer()


class TracedProvider:
    """Wraps a provider: one Langfuse generation per call with tokens and cost."""

    def __init__(self, inner: LLMProvider, tracer: Tracer, prompt_name: str) -> None:
        self._inner = inner
        self._tracer = tracer
        self.prompt_name = prompt_name
        self.name = inner.name
        self.model = inner.model

    @property
    def notes(self) -> list[str]:
        return list(getattr(self._inner, "notes", []))

    @property
    def usage(self) -> Usage:
        return self._inner.usage

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        before = (self._inner.usage.input_tokens, self._inner.usage.output_tokens)
        with self._tracer.generation(schema.__name__, self.model, user, self.prompt_name) as gen:
            out = self._inner.structured(system, user, schema)
            if gen is not None:
                u = self._inner.usage
                tin, tout = u.input_tokens - before[0], u.output_tokens - before[1]
                cost = Usage(input_tokens=tin, output_tokens=tout).cost_usd(self.model)
                gen.update(
                    output=out.model_dump(mode="json"),
                    usage_details={"input": tin, "output": tout},
                    cost_details={"total": cost} if cost is not None else None,
                )
            return out
