"""Eval suite built from approved quotes (`approved_case.v1`, written by the API on approval).

Each file holds the redacted inquiry and what Dariusz approved. The suite runs the current
pipeline on the inquiry and reports how far its draft is from the approved quote: missing and
extra lines, quantity and rate differences, total error. Real data: the files live in
eval/private/approved (gitignored). The report holds codes and numbers only.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.catalog import Catalog
from core.domain.models import JobSpec
from core.graph import QuoteFlow
from core.llm import ExtractionResult
from core.llm.provider import LLMProvider

FORMAT = "approved_case.v1"


@dataclass(frozen=True)
class ApprovedCase:
    case_id: str
    text: str
    spec: dict[str, Any]
    lines: tuple[dict[str, Any], ...]
    total: Decimal
    profile: str
    feedback: dict[str, Any]


@dataclass
class ApprovedResult:
    case_id: str
    status: str = "ok"  # ok | extraction_failed
    missing: list[str] = field(default_factory=list)  # approved, not in the draft
    extra: list[str] = field(default_factory=list)  # in the draft, not approved
    qty_diffs: list[tuple[str, Decimal, Decimal]] = field(
        default_factory=list
    )  # code, draft, appr.
    rate_diffs: list[tuple[str, Decimal, Decimal]] = field(default_factory=list)
    draft_total: Decimal | None = None
    approved_total: Decimal = Decimal(0)
    human_changes: int = 0  # lines added, removed or changed by Dariusz when the case was approved
    message_edited: bool = False

    @property
    def total_error_pct(self) -> Decimal | None:
        if self.draft_total is None or self.approved_total == 0:
            return None
        return abs(self.draft_total - self.approved_total) / self.approved_total * 100


def load_approved(directory: Path) -> list[ApprovedCase]:
    cases = []
    for p in sorted(directory.glob("approved-*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        if d.get("format") != FORMAT:
            continue
        cases.append(
            ApprovedCase(
                case_id=d["case_id"],
                text=d["source"]["inquiry_text"],
                spec=d["labels"]["jobspec"],
                lines=tuple(d["labels"]["quote_lines"]),
                total=Decimal(d["labels"]["total"]),
                profile=d["labels"]["profile"],
                feedback=d.get("feedback", {}),
            )
        )
    return cases


def oracle_from_approved(case: ApprovedCase) -> ExtractionResult:
    """What a perfect extractor would say: the approved scope (for --provider fake)."""
    spec = JobSpec.model_validate(case.spec)
    return ExtractionResult.model_validate(
        {
            "rooms": [
                {
                    "name": r.name,
                    "length_m": r.length_m,
                    "width_m": r.width_m,
                    "height_m": r.height_m,
                    "floor_area_m2": r.floor_area_m2,
                    "tiled_walls_m": list(r.tiled_walls_m),
                }
                for r in spec.rooms
            ],
            "scope": [
                {
                    "code": i.code,
                    "room": i.room,
                    "qty": i.qty if i.basis is None else None,
                    "basis": i.basis,
                    "flags": list(i.flags),
                    "conditional": i.conditional,
                }
                for i in spec.scope
            ],
            "signals": list(spec.signals),
        }
    )


def run_approved(
    cases: list[ApprovedCase], catalog: Catalog, provider: LLMProvider
) -> list[ApprovedResult]:
    flow = QuoteFlow(catalog, provider)
    out: list[ApprovedResult] = []
    try:
        for c in cases:
            r = ApprovedResult(case_id=c.case_id, approved_total=c.total)
            fb = c.feedback
            r.human_changes = (
                len(fb.get("lines_added", []))
                + len(fb.get("lines_removed", []))
                + len(fb.get("lines_changed", []))
            )
            r.message_edited = bool(fb.get("message", {}).get("edited"))
            flow.start(c.case_id, c.text)
            st = flow.graph.get_state(flow._cfg(c.case_id)).values
            if not st.get("quote"):
                r.status = "extraction_failed"
                out.append(r)
                continue
            draft = {ln["code"]: ln for ln in st["quote"]["lines"] if ln["kind"] == "item"}
            appr = {ln["code"]: ln for ln in c.lines}
            r.missing = sorted(appr.keys() - draft.keys())
            r.extra = sorted(draft.keys() - appr.keys())
            for code in sorted(draft.keys() & appr.keys()):
                dq, aq = Decimal(draft[code]["qty"]), Decimal(appr[code]["qty"])
                if dq != aq:
                    r.qty_diffs.append((code, dq, aq))
                if appr[code].get("price_override"):
                    continue  # a hand-set rate is Dariusz's call, not a rate error
                dr, ar = Decimal(draft[code]["unit_rate"]), Decimal(appr[code]["unit_rate"])
                if dr != ar:
                    r.rate_diffs.append((code, dr, ar))
            r.draft_total = Decimal(st["quote"]["total"])
            out.append(r)
    finally:
        flow.close()
    return out


def write_approved_report(
    results: list[ApprovedResult], provider_name: str, out_dir: Path, today: date | None = None
) -> Path:
    d = (today or date.today()).isoformat()
    ok = [r for r in results if r.status == "ok"]
    n = len(results)
    tot_appr = sum(len(r.missing) for r in ok)
    exact = sum(1 for r in ok if r.draft_total == r.approved_total)
    errs = [e for r in ok if (e := r.total_error_pct) is not None]
    lines = [
        f"# Approved suite: draft vs approved ({d}, {provider_name})",
        "",
        f"Cases: {n}. Extraction failed: {n - len(ok)}. Exact total: {exact}/{len(ok)}.",
        f"Mean total error: {(sum(errs) / len(errs)):.1f}%." if errs else "Mean total error: n/a.",
        f"Lines missing from the draft: {tot_appr}. Lines the draft had and Dariusz removed: "
        f"{sum(len(r.extra) for r in ok)}.",
        f"Quantity differences: {sum(len(r.qty_diffs) for r in ok)}. "
        f"Rate differences (not hand-set): {sum(len(r.rate_diffs) for r in ok)}.",
        f"Messages edited by hand: {sum(r.message_edited for r in results)}/{n}. "
        f"Mean lines changed by hand at review: "
        f"{(sum(r.human_changes for r in results) / n) if n else 0:.1f}.",
        "",
        "| Case | Status | Draft total | Approved | Error | Missing | Extra | Qty | Rate |",
        "|---|---|---:|---:|---:|---|---|---|---|",
    ]
    for r in results:
        e = r.total_error_pct
        lines.append(
            f"| {r.case_id} | {r.status} | {r.draft_total if r.draft_total is not None else '-'} "
            f"| {r.approved_total} | {f'{e:.1f}%' if e is not None else '-'} "
            f"| {', '.join(r.missing) or '-'} | {', '.join(r.extra) or '-'} "
            f"| {', '.join(f'{c} {a}→{b}' for c, a, b in r.qty_diffs) or '-'} "
            f"| {', '.join(f'{c} {a}→{b}' for c, a, b in r.rate_diffs) or '-'} |"
        )
    out_dir.mkdir(parents=True, exist_ok=True)
    safe = provider_name.replace(":", "_").replace("/", "_")
    path = out_dir / f"{d}-approved-{safe}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return path
