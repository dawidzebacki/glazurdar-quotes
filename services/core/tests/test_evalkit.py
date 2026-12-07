"""Harness checks on the synthetic suite with a fake provider (plumbing only)."""

from pathlib import Path

import pytest

from core.catalog import load_catalog
from core.evalkit import (
    EvalCase,
    gates,
    load_cases,
    oracle_from_labels,
    redact_case,
    run_suite,
    write_report,
)
from core.evalkit.harness import find_pii_leaks
from core.llm import ExtractionResult, FakeProvider

ROOT = Path(__file__).resolve().parents[3]
SUITE = ROOT / "eval" / "synthetic"


@pytest.fixture(scope="module")
def cases() -> list[EvalCase]:
    return load_cases(SUITE)


def _fake(cases: list[EvalCase]) -> FakeProvider:
    oracles = {redact_case(c).text: oracle_from_labels(c) for c in cases}
    return FakeProvider(lambda t: oracles[t])


def test_twenty_synthetic_cases_load(cases: list[EvalCase]) -> None:
    assert [c.id for c in cases] == [f"S{i:02d}" for i in range(1, 21)]
    assert all(c.labels_status == "reviewed_by_dawid" for c in cases)
    # S14 is the "big gaps" case: every label line is an assumption, so layer (a) is empty.
    assert [c.id for c in cases if not c.expected_codes] == ["S14"]


def test_known_names_split_into_sources(cases: list[EvalCase]) -> None:
    by = {c.id: c for c in cases}
    assert by["S01"].names.fixly_header == ("Tomek",)
    assert by["S03"].names.email_sender == ("Magdalena Zielińska <m.zielinska@example.com>",)
    assert by["S03"].phones == ("+48 500 000 101",) and by["S03"].emails
    assert by["S15"].names.signature == ("Henryk Kruk",)  # phone note: name sits in the text


def test_gates_and_report_on_synthetic_suite(
    cases: list[EvalCase], example_path: Path, tmp_path: Path
) -> None:
    results = run_suite(cases, load_catalog(example_path), _fake(cases))
    assert all(gates(results).values()), [(r.id, r.pii_leaks, r.issues) for r in results]
    assert all(r.recall == 1.0 and r.precision == 1.0 for r in results)
    report = write_report(results, cases, "fake", "synthetic", tmp_path, plumbing_only=True)
    text = report.read_text(encoding="utf-8")
    assert "PLUMBING ONLY" in text and "n=20" in text and "draft_by_model" in text


def test_no_synthetic_case_leaks_known_identifiers(cases: list[EvalCase]) -> None:
    for c in cases:
        assert find_pii_leaks(c, redact_case(c).text) == [], c.id


def test_leak_detector_sees_unredacted_text(cases: list[EvalCase]) -> None:
    s03 = next(c for c in cases if c.id == "S03")
    leaks = find_pii_leaks(s03, s03.inquiry)
    assert any(x.startswith("name:") for x in leaks) and "phone" in leaks
    assert any(x.startswith("email:") for x in leaks)


def test_gate_fails_when_model_computes_numbers(cases: list[EvalCase], example_path: Path) -> None:
    bad = ExtractionResult.model_validate(
        {"rooms": [{"name": "x", "floor_area_m2": 99.9}], "scope": [], "signals": []}
    )
    results = run_suite(cases[:1], load_catalog(example_path), FakeProvider(lambda _: bad))
    assert not gates(results)["number guard 0 violations"]


def test_missing_and_extra_codes_lower_scores(cases: list[EvalCase], example_path: Path) -> None:
    partial = ExtractionResult.model_validate(
        {"rooms": [{"name": "x"}], "scope": [{"code": "silikonowanie", "basis": "each"}]}
    )
    r = run_suite(cases[:1], load_catalog(example_path), FakeProvider(lambda _: partial))[0]
    assert r.recall == 0.0 and r.precision == 0.0 and r.extra == ["silikonowanie"]


def test_custom_codes_resolve_to_catalog(cases: list[EvalCase], example_path: Path) -> None:
    catalog = {i.code for i in load_catalog(example_path).items}
    for c in cases:
        assert c.expected_codes <= catalog, (c.id, sorted(c.expected_codes - catalog))


def test_invented_codes_count_as_errors_in_metrics(
    cases: list[EvalCase], example_path: Path
) -> None:
    case = cases[0]
    good = sorted(case.expected_codes)[0]
    res = ExtractionResult.model_validate(
        {
            "rooms": [{"name": "x"}],
            "scope": [{"code": good, "basis": "each"}, {"code": "montaz_wc", "basis": "each"}],
        }
    )
    r = run_suite([case], load_catalog(example_path), FakeProvider(lambda _: res), validator="v2")[
        0
    ]
    assert r.schema_valid and r.invalid_items == 1
    assert r.precision == 0.5  # 1 correct of (1 valid + 1 invented)
    v1 = run_suite([case], load_catalog(example_path), FakeProvider(lambda _: res), validator="v1")[
        0
    ]
    assert not v1.schema_valid  # v1 rejects the whole extraction


def test_variants_and_optional_lines_load_and_stay_out_of_the_extraction_score() -> None:
    from core.evalkit import load_case

    root = Path(__file__).resolve().parents[3] / "eval" / "synthetic"
    c = load_case(root / "S03.json", "synthetic")
    assert c.expected_variants[0]["cheaper"] == "posadzka_szpachla"
    assert "kuchnia_meble" in c.expected_optional_codes
    assert "kuchnia_meble" not in c.expected_codes  # option, assumed: not scored in layer (a)
    assert c.labels_status == "reviewed_by_dawid"


def test_reference_prices_exclude_options() -> None:
    import json

    root = Path(__file__).resolve().parents[3] / "eval" / "synthetic"
    rp = json.loads((root / "S03.json").read_text(encoding="utf-8"))["reference_price"]
    assert rp["optional_lines"] and not rp["optional_lines"][0]["in_total"]
    assert rp["variants"][0]["in_total"] == "recommended" and rp["variants"][0]["saving"] > 0
    lab = sum(x["value"] for x in rp["lines"])
    assert abs(lab - rp["labour"]) < 0.01  # options are not in labour
