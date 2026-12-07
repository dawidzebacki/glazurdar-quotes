"""CI eval: replay recorded Qwen answers for S01-S20. No model call, no network."""

from pathlib import Path

import pytest

from core.catalog import load_catalog
from core.evalkit import load_cases, run_suite
from core.evalkit.harness import hard_gates
from core.llm import ReplayProvider

ROOT = Path(__file__).resolve().parents[3]
CASSETTE = ROOT / "eval" / "cassettes" / "synthetic.json"


@pytest.mark.skipif(not CASSETTE.exists(), reason="no cassette recorded")
def test_hard_gates_hold_on_recorded_answers() -> None:
    cases = load_cases(ROOT / "eval" / "synthetic", "synthetic")
    results = run_suite(cases, load_catalog(ROOT / "rates.example.yaml"), ReplayProvider(CASSETTE))
    assert len(results) == 20
    assert all(hard_gates(results).values()), hard_gates(results)
    # priced extractions exist, so the sum check is not vacuous
    assert sum(1 for r in results if r.priced) >= 10
