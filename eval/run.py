"""Run an eval suite. From services/core:

    uv run python ../../eval/run.py --suite synthetic --provider fake
    uv run python ../../eval/run.py --suite all --provider ollama --model qwen3:8b-q4_K_M
    uv run python ../../eval/run.py --suite all --provider anthropic            # claude-sonnet-5-5
    uv run python ../../eval/run.py --suite all --provider anthropic --model claude-opus-5-5

Suites: synthetic (eval/synthetic, example rates), private (eval/private, private rates),
all (both, private rates, report goes to eval/reports).
`fake` returns an answer built from the labels and checks the plumbing only.
`anthropic` reads ANTHROPIC_API_KEY from the environment or the gitignored .env, and costs money.
`ollama` talks to a local server on 127.0.0.1:11434. Cost 0, time and tokens measured.
Exit code 1 if a hard gate fails.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from core.catalog import load_catalog
from core.evalkit import load_cases, oracle_from_labels, redact_case, run_suite, write_report
from core.evalkit.approved import (
    load_approved,
    oracle_from_approved,
    run_approved,
    write_approved_report,
)
from core.evalkit.harness import hard_gates, info_gates
from core.graph import DraftText, ProfileProposal
from core.llm import (
    ExtractionResult,
    DEFAULT_LOCAL_MODEL,
    DEFAULT_MODEL,
    AnthropicProvider,
    FakeProvider,
    OllamaProvider,
)
from core.llm.cassette import RecordingProvider, ReplayProvider
from core.llm.extraction import PROMPT_NAME
from core.llm.provider import LLMProvider
from core.observability import TracedProvider, tracer_from_env
from core.privacy import redact

ROOT = Path(__file__).resolve().parents[1]


def load_dotenv(path: Path) -> None:
    """Minimal .env reader. Sets variables that are not already set. Never prints values."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def build_provider(args: argparse.Namespace) -> LLMProvider:
    if args.provider == "replay":
        return ReplayProvider(args.cassette or ROOT / "eval" / "cassettes" / "synthetic.json")
    if args.provider == "ollama":
        return OllamaProvider(args.model or DEFAULT_LOCAL_MODEL, think=args.think)
    return AnthropicProvider(model=args.model or DEFAULT_MODEL)


def run_approved_suite(args: argparse.Namespace) -> int:
    """Draft vs approved on the cases the panel saved. Private data, private rates."""
    cases = load_approved(ROOT / "eval" / "private" / "approved")
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        print("no approved cases in eval/private/approved", file=sys.stderr)
        return 1
    catalog = load_catalog(args.rates or ROOT / "rates.private.yaml")
    provider: LLMProvider
    if args.provider == "fake":
        oracles = {redact(c.text).text: oracle_from_approved(c) for c in cases}
        provider = FakeProvider(
            by_schema={
                ExtractionResult: lambda text: oracles[text],
                ProfileProposal: lambda _: ProfileProposal(profile="standard", reason="fake"),
                DraftText: lambda _: DraftText(intro="Dziękujemy.", closing="Prosimy o uwagi."),
            }
        )
    else:
        provider = build_provider(args)
    results = run_approved(cases, catalog, provider)
    path = write_approved_report(results, provider.name, ROOT / "eval" / "reports")
    print(f"report: {path}")
    return 0


def main() -> int:
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument(
        "--suite", choices=["synthetic", "private", "all", "approved"], default="synthetic"
    )
    ap.add_argument("--provider", choices=["fake", "anthropic", "ollama", "replay"], default="fake")
    ap.add_argument("--model", default=None)
    ap.add_argument("--rates", type=Path, default=None)
    ap.add_argument("--validator", choices=["v1", "v2"], default="v2")
    ap.add_argument("--think", action="store_true", help="Qwen3 only: turn thinking on")
    ap.add_argument("--prompt", default=PROMPT_NAME, help="extraction prompt, e.g. extract.v3")
    ap.add_argument("--record", type=Path, help="save every model answer to this cassette file")
    ap.add_argument("--cassette", type=Path, help="cassette to replay (--provider replay)")
    ap.add_argument("--guard", choices=["v1", "v2"], default="v2")
    ap.add_argument("--trace", action="store_true", help="send traces to Langfuse")
    ap.add_argument("--limit", type=int, default=None, help="first N cases only (smoke runs)")
    args = ap.parse_args()

    if args.suite == "approved":
        return run_approved_suite(args)

    cases = []
    if args.suite in ("synthetic", "all"):
        cases += load_cases(ROOT / "eval" / "synthetic", "synthetic")
    if args.suite in ("private", "all"):
        cases = load_cases(ROOT / "eval" / "private", "private") + cases
    if args.limit:
        cases = cases[: args.limit]
    if not cases:
        print("no cases found", file=sys.stderr)
        return 1
    uses_private = args.suite != "synthetic"
    rates = args.rates or ROOT / ("rates.private.yaml" if uses_private else "rates.example.yaml")
    catalog = load_catalog(rates)

    provider: LLMProvider
    if args.provider == "fake":
        oracles = {redact_case(c).text: oracle_from_labels(c) for c in cases}
        provider = FakeProvider(lambda text: oracles[text])
    elif args.provider == "replay":
        provider = ReplayProvider(args.cassette or ROOT / "eval" / "cassettes" / "synthetic.json")
    elif args.provider == "ollama":
        provider = OllamaProvider(args.model or DEFAULT_LOCAL_MODEL, think=args.think)
    else:
        provider = AnthropicProvider(model=args.model or DEFAULT_MODEL)

    if args.record:
        provider = RecordingProvider(provider, args.record)
    # Tracing: on by default for the synthetic suite when Langfuse keys exist. Off for the private
    # suite (case A) unless --trace is given. Only redacted text reaches any provider or tracer.
    tracer = tracer_from_env()
    want_trace = args.trace or (args.suite == "synthetic" and args.provider != "replay")
    if want_trace and tracer.enabled:
        provider = TracedProvider(provider, tracer, args.prompt)
        print("tracing: on (Langfuse)")
    elif args.trace:
        print("tracing requested but LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are not set")
    results = run_suite(
        cases,
        catalog,
        provider,
        progress=lambda m: print(m, flush=True),
        validator=args.validator,
        prompt=args.prompt,
        guard=args.guard,
    )
    # Reports with real-case detail stay inside the repo only because they hold no client data.
    path = write_report(
        results,
        cases,
        provider.name,
        args.suite,
        ROOT / "eval" / "reports",
        args.provider == "fake",
        usage=provider.usage,
        model=provider.model,
        run_label="Local run" if args.provider == "ollama" else "Run",
        provider_notes=provider,
        validator=args.validator,
        prompt=args.prompt,
        guard=args.guard,
    )
    print(f"report: {path}")
    flush = getattr(tracer, "flush", None)
    if flush is not None and want_trace:
        flush()
    ok = True
    for name, passed in hard_gates(results).items():
        print(("PASS " if passed else "FAIL ") + name)
        ok &= passed
    for name, passed in info_gates(results).items():
        print(("pass (info) " if passed else "fail (info) ") + name)
    return 0 if ok else 1  # only hard gates decide the exit code


if __name__ == "__main__":
    sys.exit(main())
