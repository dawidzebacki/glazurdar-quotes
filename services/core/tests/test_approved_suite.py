"""The approved suite: draft vs approved, from `approved_case.v1` files."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from core.catalog import load_catalog
from core.evalkit.approved import (
    load_approved,
    oracle_from_approved,
    run_approved,
    write_approved_report,
)
from core.graph import DraftText, ProfileProposal, QuoteFlow, ReviewDecision
from core.llm import ExtractionResult, FakeProvider

TEXT = "Łazienka 4,8 m2, stan deweloperski. Stelaż WC."
EXT = ExtractionResult.model_validate(
    {
        "rooms": [{"name": "lazienka", "floor_area_m2": 4.8}],
        "scope": [
            {"code": "plytki_podloga", "basis": "floor_m2", "room": "lazienka"},
            {"code": "stelaz_wc", "qty": 1},
        ],
        "signals": ["building:developer_state"],
    }
)


def _provider(ext: ExtractionResult) -> FakeProvider:
    return FakeProvider(
        by_schema={
            ExtractionResult: lambda _: ext,
            ProfileProposal: lambda _: ProfileProposal(profile="standard", reason="x"),
            DraftText: lambda _: DraftText(intro="Dziękujemy.", closing="Prosimy o uwagi."),
        }
    )


def _approved_file(directory: Path, example_path: Path) -> None:
    """What the API writes: run the flow, change a line by hand, approve, dump labels."""
    from decimal import Decimal

    from core.graph import LineEditIn

    flow = QuoteFlow(load_catalog(example_path), _provider(EXT))
    flow.start("c1", TEXT)
    flow.resume(
        "c1",
        ReviewDecision(
            action="edit",
            drop_codes=["stelaz_wc"],
            line_edits=[LineEditIn(code="plytki_podloga", unit_rate=Decimal(999))],
        ),
    )
    st = flow.graph.get_state(flow._cfg("c1")).values
    spec = dict(st["spec"])
    spec["scope"] = [i for i in spec["scope"] if i["code"] != "stelaz_wc"]
    quote = st["quote"]
    case = {
        "format": "approved_case.v1",
        "case_id": "approved-c1",
        "source": {"channel": "fixly", "inquiry_text": st["redacted_text"]},
        "labels": {
            "jobspec": spec,
            "profile": quote["profile"],
            "quote_lines": [x for x in quote["lines"] if x["kind"] == "item"],
            "total": quote["total"],
        },
        "feedback": {"lines_removed": [{"code": "stelaz_wc"}], "message": {"edited": True}},
    }
    (directory / "approved-c1.json").write_text(json.dumps(case), encoding="utf-8")
    flow.close()


def test_approved_suite_reports_the_gap_between_draft_and_approved(
    example_path: Path, tmp_path: Path
) -> None:
    _approved_file(tmp_path, example_path)
    cases = load_approved(tmp_path)
    assert [c.case_id for c in cases] == ["approved-c1"]
    cat = load_catalog(example_path)
    res = run_approved(cases, cat, _provider(EXT))[0]  # the draft still has the stelaż
    assert res.status == "ok" and res.extra == ["stelaz_wc"] and res.missing == []
    assert res.draft_total != res.approved_total and res.total_error_pct
    assert res.human_changes == 1 and res.message_edited
    # The hand-set rate is Dariusz's call: it is not counted as a rate error.
    assert res.rate_diffs == []
    path = write_approved_report([res], "fake", tmp_path / "reports", date(2026, 12, 8))
    text = path.read_text(encoding="utf-8")
    assert "approved-c1" in text and "stelaz_wc" in text and "Exact total: 0/1" in text


def test_oracle_from_approved_reproduces_the_approved_scope(
    example_path: Path, tmp_path: Path
) -> None:
    _approved_file(tmp_path, example_path)
    case = load_approved(tmp_path)[0]
    cat = load_catalog(example_path)
    oracle = oracle_from_approved(case)
    provider = _provider(oracle)
    res = run_approved([case], cat, provider)[0]
    assert res.missing == [] and res.extra == []
