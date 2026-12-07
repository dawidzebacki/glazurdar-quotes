"""Small provider interface so a second provider can be compared in evals."""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from core.privacy import assert_redacted

T = TypeVar("T", bound=BaseModel)
log = logging.getLogger("glazurdar.llm")

DEFAULT_MODEL = "claude-sonnet-5-5"
DEFAULT_LOCAL_MODEL = "qwen3:8b"

# USD per million tokens (input, output). Source: Anthropic price list, checked 2026-12-06.
PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    "claude-sonnet-5-5": (2.0, 10.0),
    "claude-opus-5-5": (4.0, 20.0),
}


@dataclass
class Usage:
    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    seconds: float = 0.0
    retries: int = 0

    def cost_usd(self, model: str) -> float | None:
        price = PRICES_PER_MTOK.get(model)
        if price is None:
            return None
        return (self.input_tokens * price[0] + self.output_tokens * price[1]) / 1_000_000


class LLMOutputError(RuntimeError):
    """The model gave no usable structured output after the allowed retry."""


class LLMRefusalError(LLMOutputError):
    """The model refused (or returned nothing parsable) twice."""


class LLMProvider(Protocol):
    name: str
    model: str
    usage: Usage

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        """Return an instance of `schema`. `user` must already be redacted."""
        ...


class AnthropicProvider:
    """Claude via the Anthropic API, structured output through `messages.parse`.

    A refusal is an error. One client-side retry, then `LLMRefusalError`. Every refusal is logged
    (model, category, attempt) but never the text, which may hold client data.
    No server-side fallbacks.
    """

    def __init__(self, model: str = DEFAULT_MODEL, max_tokens: int = 16000) -> None:
        import anthropic

        self.model = model
        self.name = f"anthropic:{model}"
        self.usage = Usage()
        self._max_tokens = max_tokens
        self._client = anthropic.Anthropic()  # key from env or `ant auth login`

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        assert_redacted(user)  # hard rule 5, defence in depth
        last = "unknown"
        for attempt in (1, 2):
            t0 = time.perf_counter()
            resp = self._client.messages.parse(
                model=self.model,
                max_tokens=self._max_tokens,
                system=system,
                messages=[{"role": "user", "content": user}],
                output_format=schema,
            )
            self.usage.calls += 1
            self.usage.seconds += time.perf_counter() - t0
            self.usage.input_tokens += resp.usage.input_tokens
            self.usage.output_tokens += resp.usage.output_tokens
            if resp.stop_reason != "refusal" and resp.parsed_output is not None:
                return resp.parsed_output
            details = getattr(resp, "stop_details", None)
            category = getattr(details, "category", None)
            last = f"stop_reason={resp.stop_reason} category={category}"
            log.warning("llm refusal model=%s attempt=%d %s", self.model, attempt, last)
            if attempt == 1:
                self.usage.retries += 1
        raise LLMRefusalError(f"{self.model}: {last} after 2 attempts")


def _json_text(content: str) -> str:
    """The JSON object in a model answer: strips code fences and chatter around it."""
    c = content.strip()
    if c.startswith("{"):
        return c
    start, end = c.find("{"), c.rfind("}")
    return c[start : end + 1] if start != -1 and end > start else c


def flat_schema(schema: type[BaseModel]) -> dict[str, Any]:
    """JSON schema without $ref, titles, defaults or anyOf-null, which llama.cpp grammars reject."""
    raw = schema.model_json_schema()
    defs: dict[str, Any] = raw.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        if "$ref" in node:
            return walk(defs[node["$ref"].rsplit("/", 1)[-1]])
        any_of = node.get("anyOf")
        if isinstance(any_of, list):
            options = [o for o in any_of if o != {"type": "null"}]
            if len(options) == 1 and len(any_of) == 2:
                merged = walk(options[0])
                if isinstance(merged, dict) and isinstance(merged.get("type"), str):
                    return {**merged, "type": [merged["type"], "null"]}
                return merged
        return {k: walk(v) for k, v in node.items() if k not in ("title", "default", "$defs")}

    out: dict[str, Any] = walk(raw)
    return out


class OllamaProvider:
    """Local model through Ollama. Structured output via the JSON schema in `format`.

    Temperature 0.1. Cost is 0, time and tokens are measured. A schema error or an empty answer
    is retried once on the client side, logged without the text, then raised as LLMOutputError.
    """

    def __init__(
        self,
        model: str,
        host: str = "http://127.0.0.1:11434",
        temperature: float = 0.1,
        num_ctx: int = 8192,
        num_predict: int = 3000,
        timeout: float = 300.0,
        think: bool = False,
    ) -> None:
        self.model = model
        self.name = f"ollama:{model}"
        self.usage = Usage()
        self._url = host.rstrip("/") + "/api/chat"
        self._temperature = temperature
        self._num_ctx = num_ctx
        self._think = think
        self._num_predict = num_predict  # hard cap: a grammar loop must not run forever
        self._timeout = timeout
        self._grammar = True  # False after the server rejects `format` for this model
        self.notes: list[str] = (
            [f"thinking: {'on' if think else 'off'}"] if "qwen3" in model else []
        )

    def _chat(self, system: str, user: str, schema: type[T]) -> dict[str, Any]:
        sch = flat_schema(schema)
        if not self._grammar:  # prompt mode: no grammar, the schema goes into the system prompt
            schema_text = json.dumps(sch, ensure_ascii=False)
            system = (
                f"{system}\n\nOdpowiedz WYŁĄCZNIE jednym obiektem JSON zgodnym z tym schematem "
                f"JSON, bez komentarzy i bez bloków kodu:\n{schema_text}"
            )
        body: dict[str, Any] = {
            "model": self.model,
            "stream": False,
            "options": {
                "temperature": self._temperature,
                "num_ctx": self._num_ctx,
                "num_predict": self._num_predict,
            },
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if self._grammar:
            body["format"] = sch
        if self.model.startswith("qwen3"):
            body["think"] = self._think  # hybrid model: False skips the reasoning phase
        req = urllib.request.Request(
            self._url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self._timeout) as r:  # noqa: S310
                out: dict[str, Any] = json.loads(r.read())
        except TimeoutError as exc:
            raise LLMOutputError(f"{self.model}: timeout after {self._timeout}s") from exc
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "replace")[:300]
            if self._grammar and exc.code == 400 and "sampler" in detail:
                # Some models (Bielik here) cannot build a grammar sampler. Fall back, say so.
                self._grammar = False
                msg = "server rejected `format` (JSON schema): structured output via prompt only"
                self.notes.append(msg)
                log.warning("ollama model=%s %s", self.model, msg)
                return self._chat(system, user, schema)
            raise LLMOutputError(f"{self.model}: HTTP {exc.code} {detail}") from exc
        return out

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        assert_redacted(user)
        last = "unknown"
        for attempt in (1, 2):
            t0 = time.perf_counter()
            out = self._chat(system, user, schema)
            self.usage.calls += 1
            self.usage.seconds += time.perf_counter() - t0
            self.usage.input_tokens += int(out.get("prompt_eval_count", 0))
            self.usage.output_tokens += int(out.get("eval_count", 0))
            content = str(out.get("message", {}).get("content", ""))
            try:
                return schema.model_validate_json(_json_text(content))
            except ValueError as exc:  # pydantic ValidationError and bad JSON both land here
                last = f"{type(exc).__name__} done_reason={out.get('done_reason')}"
                log.warning("ollama bad output model=%s attempt=%d %s", self.model, attempt, last)
                if attempt == 1:
                    self.usage.retries += 1
        raise LLMOutputError(f"{self.model}: {last} after 2 attempts")


class FakeProvider:
    """Deterministic provider for tests and for checking the eval plumbing.

    `responder(user_text)` returns the object to hand back. It never calls a network.
    """

    name = "fake"
    model = "fake"

    def __init__(
        self,
        responder: Callable[[str], BaseModel] | None = None,
        by_schema: dict[type, Callable[[str], BaseModel]] | None = None,
    ) -> None:
        self._responder = responder
        self._by_schema = by_schema or {}
        self.usage = Usage()

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        assert_redacted(user)
        self.usage.calls += 1
        fn = self._by_schema.get(schema, self._responder)
        if fn is None:
            raise KeyError(f"FakeProvider has no responder for {schema.__name__}")
        out = fn(user)
        if not isinstance(out, schema):
            out = schema.model_validate(out.model_dump())
        return out
