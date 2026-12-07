"""Rules -> quantities -> pricing on a synthetic bathroom, with example rates."""

from decimal import Decimal as D
from pathlib import Path

from core.assumptions import Signal, apply_rules
from core.catalog import load_catalog
from core.domain import JobSpec, Profile, Room, ScopeItem
from core.pricing import price_job


def test_synthetic_bathroom_end_to_end(example_path: Path) -> None:
    cat = load_catalog(example_path)
    spec = JobSpec(
        inquiry_id="syn-1",
        rooms=(Room(name="lazienka", floor_area_m2=D("4.8")),),
        scope=(
            ScopeItem(code="plytki_podloga", basis="floor_m2"),
            ScopeItem(code="plytki_sciana", basis="wet_walls_m2"),
            ScopeItem(code="stelaz_wc", basis="each"),
            ScopeItem(code="bialy_montaz_lazienka", basis="each"),
        ),
        signals=(
            Signal.DEVELOPER_STATE.value,
            Signal.WALK_IN_SHOWER.value,
            Signal.LONG_SIDE_100.value,
            Signal.FLOOR_AREA_ONLY.value,
        ),
    )
    quote = price_job(apply_rules(spec), cat, Profile.STANDARD, quote_id="syn-1")
    codes = {ln.code for ln in quote.lines}
    assert {"hydroizolacja", "spadki_prysznic", "gruntowanie", "logistyka"} <= codes
    assert quote.total == sum((ln.amount for ln in quote.lines), D(0))
    assert len(quote.assumptions) >= 3
    # the profile never leaks into client-facing text
    blob = " ".join([a.text for a in quote.assumptions] + [ln.name for ln in quote.lines])
    assert "premium" not in blob.lower() and "standard" not in blob.lower()
