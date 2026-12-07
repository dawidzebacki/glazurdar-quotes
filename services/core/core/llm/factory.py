"""Pick the provider from environment variables. No code change between environments.

Fronts: "default" (dev and evals), "tool" (Dariusz's tool), "form" (public form, Phase 8).
Variables: LLM_PROVIDER / LLM_MODEL, TOOL_LLM_PROVIDER / TOOL_LLM_MODEL, FORM_LLM_PROVIDER /
FORM_LLM_MODEL. A front falls back to the default pair, and the default to ollama + qwen3:8b.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

from core.llm.provider import (
    DEFAULT_LOCAL_MODEL,
    DEFAULT_MODEL,
    AnthropicProvider,
    LLMProvider,
    OllamaProvider,
)

FRONTS = {"default": "", "tool": "TOOL_", "form": "FORM_"}


def provider_from_env(front: str = "default", env: Mapping[str, str] | None = None) -> LLMProvider:
    e = os.environ if env is None else env
    if front not in FRONTS:
        raise ValueError(f"unknown front {front!r}, expected one of {sorted(FRONTS)}")
    pre = FRONTS[front]
    if pre and e.get(f"{pre}LLM_PROVIDER"):  # the front has its own pair: never mix with defaults
        name, model = e[f"{pre}LLM_PROVIDER"].lower(), e.get(f"{pre}LLM_MODEL")
    else:
        name, model = (e.get("LLM_PROVIDER") or "ollama").lower(), e.get("LLM_MODEL")
    if name == "ollama":
        host = e.get(
            "OLLAMA_HOST"
        )  # a container reaches the host as http://host.docker.internal:11434
        if host:
            return OllamaProvider(model or DEFAULT_LOCAL_MODEL, host=host)
        return OllamaProvider(model or DEFAULT_LOCAL_MODEL)
    if name == "anthropic":
        return AnthropicProvider(model or DEFAULT_MODEL)
    if name == "groq":
        raise NotImplementedError("groq is added in Phase 8, not before (PLAN section 2)")
    raise ValueError(f"unknown LLM provider {name!r}")
