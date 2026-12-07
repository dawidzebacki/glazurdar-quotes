"""Render a Fixly message and a PDF offer for a synthetic case, from its labels.

Usage, from services/core:
    uv run python ../../eval/render_sample.py S02 [--provider ollama] [--out ../../eval/samples]
Synthetic cases only. Case A is rendered by data/private/render_case_a.py into data/private/.
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

from core.catalog import load_catalog
from core.evalkit.samples import quote_from_labels
from core.llm import FakeProvider, OllamaProvider
from core.render import (
    ClientInfo,
    DocumentOptions,
    RenderConfig,
    build_document,
    html_to_pdf,
    render_fixly,
    render_html,
)

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("case")
    ap.add_argument("--provider", choices=["none", "ollama"], default="none")
    ap.add_argument("--smooth", action="store_true", help="let the model smooth the scope sentence")
    ap.add_argument("--out", type=Path, default=ROOT / "eval" / "samples")
    args = ap.parse_args()

    catalog = load_catalog(ROOT / "rates.example.yaml")  # synthetic rates only
    path = ROOT / "eval" / "synthetic" / f"{args.case}.json"
    spec, quote, raw = quote_from_labels(path, catalog)
    names = raw.get("known_names", {})
    first = (names.get("fixly_header") or [None])[0]
    loc = raw.get("location", {})
    client = ClientInfo(first_name=first, city=loc.get("city"), district=loc.get("district"))
    cfg = RenderConfig()
    provider = OllamaProvider("qwen3:8b") if args.provider == "ollama" else None
    msg = render_fixly(quote, spec, catalog, client, cfg, provider, smooth=args.smooth)
    doc = build_document(
        quote, spec, catalog, cfg, client,
        DocumentOptions(show_why_us=True, issue_date=date.today()),
    )  # fmt: skip
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / f"{args.case}.fixly.txt").write_text(
        msg.text + "\n", encoding="utf-8", newline="\n"
    )
    engine = html_to_pdf(render_html(doc, cfg), args.out / f"{args.case}.pdf")
    print(
        f"fixly: {len(msg.text)} chars ({msg.body_chars} without assumptions), prose fallback: {msg.used_fallback_prose}"
    )
    print(f"pdf: engine={engine}, total {quote.total}")
    for w in msg.warnings + doc.warnings:
        print("warning:", w)
    return 0


if __name__ == "__main__":
    sys.exit(main())
