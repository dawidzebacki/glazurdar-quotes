# GlazurDar Quotes

A quoting assistant for a small tiling and finishing contractor. It reads a client inquiry, extracts the
scope, fills the gaps with explicit assumptions, prices the job with deterministic code and drafts a quote
for the contractor to approve. **Nothing reaches a client without a human approving it.**

Built as a real tool for a real person, then cleaned up for public view. Everything in this repository runs
on synthetic data: made-up clients, made-up rates (`rates.example.yaml`), recorded model answers.

## The idea in one rule

**The model never computes prices, quantities or totals.**

It extracts structure ("a 4 m² bathroom, walk-in shower, 60x120 tiles"), proposes assumptions and writes prose
without numbers. Every number comes from plain Python (`core/geometry`, `core/pricing`). A guard checks that
the model's text contains no amount the pricing code did not produce. The total always equals the sum of its
lines, and property-based tests (Hypothesis) hold that line.

## How a quote is made

```
inquiry text ──▶ redact PII ──▶ extract (LLM → JobSpec) ──▶ assumption rules ──▶ geometry
      ──▶ pricing (pure Python) ──▶ draft prose (LLM, no numbers) ──▶ HUMAN REVIEW ──▶ Fixly message / PDF
```

- `redact`: names, phones, e-mails and street addresses are replaced with tokens before any model call.
  Only redacted text reaches a provider, a trace or a log. Redaction has its own tests.
- `extract`: structured output validated against a catalog of priced items. Unknown codes are rejected.
- `assume`: a rule engine (no LLM) adds explicit assumptions ("old building: demolition and rubble removal").
  They are printed in the quote, so the client can correct them.
- `price`: rates × quantities × modifiers, discounts, logistics, rounding. Pure functions.
- `review`: a LangGraph interrupt. The contractor edits lines, assumptions and the internal profile.
  Each save is a new version.

## What is in here

| Path | What |
|---|---|
| `services/core` | Domain logic: catalog, geometry, assumptions, pricing, materials, privacy, LLM wrapper, LangGraph flow, rendering (Python 3.12, Pydantic v2) |
| `services/api` | FastAPI service around the core, Postgres storage, encrypted client table |
| `apps/web` | Next.js panel: paste an inquiry, review, edit, export |
| `eval/` | Eval harness, 20 synthetic cases, recorded model answers (cassettes), reports |
| `deploy/` | Docker Compose, Caddy, backup and restore scripts |
| `desktop/` | One-click Windows launcher (PowerShell): start, stop, update, daily encrypted backups, desktop shortcut. The panel can run on a single PC with a local model |
| `rates.example.yaml` | **Synthetic** rates. Real rates are a private business asset and live outside the repo |

## Evals and CI gates

The model is tested like any other component. CI has no model: answers for the 20 synthetic cases are recorded
once (`eval/cassettes/`) and replayed.

Hard gates (they block CI): total equals the sum of its lines, no known identifier survives redaction, every
catalog code in an extraction is valid. Model-quality gates (schema validity, number guard on live runs) are
informational, because they depend on which model is plugged in.

```
cd services/core
uv sync --locked
uv run python -m pytest -q
uv run python ../../eval/run.py --suite synthetic --provider replay
```

## Models

Configured per environment, no code change: a small local model through Ollama for everyday work, an Anthropic
model for the production tool. `eval/reports/` holds run output from the synthetic suite.

## What I would change next

See `docs/CASE-STUDY.md` for the decisions, what went wrong and what is still open.

## License

All rights reserved unless a license file says otherwise.
