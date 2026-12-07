# core

Domain logic for the GlazurDar quoting assistant. No LLM in Phase 0.

```bash
uv sync
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest
```

- `core/domain`: Pydantic models. `Quote` refuses a total that differs from the sum of its included lines.
- `core/catalog`: loads and validates a rates file (`rates.example.yaml` in the repo root, or the private one).

Tests that need `rates.private.yaml` skip themselves when it is absent.

## Phase 2

- `core/privacy`: PII redaction (`redact`) and a leak guard (`assert_redacted`) that every LLM call passes through.
  Names are caught only via `known_names` and cue phrases. Review what you send.
- `core/llm`: provider interface (`AnthropicProvider`, `FakeProvider`), versioned prompt in
  `core/llm/prompts/extract.v1.md`, extraction to `JobSpec`, and a number guard (every number the model
  returns must appear in the inquiry).
- `core/evalkit` + `eval/run.py`: eval harness. `--provider fake` checks plumbing only. `--provider anthropic`
  runs the real model (needs credentials, costs money). Never edit a released prompt version, add `v2`.
