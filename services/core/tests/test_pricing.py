from decimal import Decimal as D
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from core.catalog import load_catalog
from core.catalog.trips import estimate_trips, parse_trips_rule
from core.domain import JobSpec, LineKind, Profile, ScopeItem
from core.materials import estimate_materials
from core.pricing import PricingError, price_job


@pytest.fixture(scope="module")
def cat(example_path: Path):  # type: ignore[no-untyped-def]
    return load_catalog(example_path)


def _spec(cat, items: list[tuple[str, D]]) -> JobSpec:  # type: ignore[no-untyped-def]
    return JobSpec(inquiry_id="i", scope=tuple(ScopeItem(code=c, qty=q) for c, q in items))


def test_line_math_and_total(cat) -> None:  # type: ignore[no-untyped-def]
    q = price_job(_spec(cat, [("gruntowanie", D(10))]), cat, Profile.STANDARD, quote_id="q")
    rate = cat.item("gruntowanie").standard
    line = q.lines[0]
    assert line.unit_rate == rate and line.amount == rate * 10
    assert q.total % 50 == 0
    assert q.total == sum((ln.amount for ln in q.lines), D(0))


def test_premium_multiplier_and_never_below_standard(cat) -> None:  # type: ignore[no-untyped-def]
    spec = _spec(cat, [("plytki_sciana", D(20)), ("hydroizolacja", D(8))])
    std = price_job(spec, cat, Profile.STANDARD, quote_id="a")
    prem = price_job(spec, cat, Profile.PREMIUM, quote_id="a")
    assert prem.total >= std.total
    assert prem.lines[0].unit_rate == (
        cat.item("plytki_sciana").standard * cat.profiles["premium"].multiplier
    ).quantize(D("0.01"))


def test_modifier_applies_only_to_matching_category(cat) -> None:  # type: ignore[no-untyped-def]
    spec = JobSpec(
        inquiry_id="i",
        scope=(
            ScopeItem(code="plytki_podloga", qty=D(5), flags=("large_format",)),
            ScopeItem(code="gruntowanie", qty=D(5), flags=("large_format",)),
        ),
    )
    q = price_job(spec, cat, Profile.STANDARD, quote_id="q")
    by = {ln.code: ln for ln in q.lines}
    factor = cat.modifiers["large_format"].factor
    assert by["plytki_podloga"].unit_rate == (cat.item("plytki_podloga").standard * factor)
    assert by["gruntowanie"].unit_rate == cat.item("gruntowanie").standard


def test_unknown_modifier_flag_fails(cat) -> None:  # type: ignore[no-untyped-def]
    spec = JobSpec(inquiry_id="i", scope=(ScopeItem(code="gladz", qty=D(1), flags=("bogus",)),))
    with pytest.raises(PricingError):
        price_job(spec, cat, Profile.STANDARD, quote_id="q")


def test_same_item_in_two_rooms_is_one_line(cat) -> None:  # type: ignore[no-untyped-def]
    q = price_job(
        _spec(cat, [("gladz", D(10)), ("gladz", D("5.5"))]), cat, Profile.STANDARD, quote_id="q"
    )
    assert [ln.qty for ln in q.lines if ln.code == "gladz"] == [D("15.50")]


def test_volume_discount_over_threshold(cat) -> None:  # type: ignore[no-untyped-def]
    tier = cat.discounts.volume[0]
    qty = tier.labour_above / cat.item("gladz").standard + 50
    q = price_job(_spec(cat, [("gladz", qty)]), cat, Profile.STANDARD, quote_id="q")
    kinds = [ln.kind for ln in q.lines]
    assert LineKind.DISCOUNT in kinds
    below = price_job(_spec(cat, [("gladz", D(5))]), cat, Profile.STANDARD, quote_id="q")
    assert LineKind.DISCOUNT not in [ln.kind for ln in below.lines]


def test_negotiated_discount_is_separate_line_rates_untouched(cat) -> None:  # type: ignore[no-untyped-def]
    spec = _spec(cat, [("gladz", D(40))])
    base = price_job(spec, cat, Profile.STANDARD, quote_id="q")
    neg = price_job(
        spec,
        cat,
        Profile.STANDARD,
        quote_id="q",
        negotiated_discount_pln=D(300),
        negotiated_note="po rozmowie",
    )
    assert neg.lines[0].unit_rate == base.lines[0].unit_rate
    assert any(ln.code == "rabat_negocjowany" and ln.amount == D(-300) for ln in neg.lines)
    with pytest.raises(PricingError):
        price_job(spec, cat, Profile.STANDARD, quote_id="q", negotiated_discount_pln=D(-5))


def test_conditional_excluded_or_included(cat) -> None:  # type: ignore[no-untyped-def]
    spec = JobSpec(
        inquiry_id="i",
        scope=(
            ScopeItem(code="gladz", qty=D(10)),
            ScopeItem(code="wylewka", qty=D(10), conditional=True),
        ),
    )
    inc = price_job(spec, cat, Profile.STANDARD, quote_id="q", include_conditional=True)
    exc = price_job(spec, cat, Profile.STANDARD, quote_id="q", include_conditional=False)
    assert inc.total > exc.total
    cond = next(ln for ln in exc.lines if ln.code == "wylewka")
    assert cond.conditional and not cond.included and cond.note is None


def test_trips_rule() -> None:
    assert parse_trips_rule("max(2, ceil(labour / 3000))") == (2, 3000)
    assert estimate_trips("max(2, ceil(labour / 3000))", D(1000)) == 2
    assert estimate_trips("max(2, ceil(labour / 3000))", D(9001)) == 4
    with pytest.raises(ValueError):
        parse_trips_rule("__import__('os')")


def test_logistics_is_one_line(cat) -> None:  # type: ignore[no-untyped-def]
    q = price_job(_spec(cat, [("gladz", D(10))]), cat, Profile.STANDARD, quote_id="q")
    logi = [ln for ln in q.lines if ln.kind is LineKind.LOGISTICS]
    assert len(logi) == 1 and logi[0].amount == 2 * cat.logistics.per_trip_pln


@settings(suppress_health_check=[HealthCheck.function_scoped_fixture], max_examples=200)
@given(
    items=st.lists(
        st.tuples(st.integers(0, 45), st.decimals(min_value="0.01", max_value="400", places=2)),
        min_size=1,
        max_size=25,
    ),
    premium=st.booleans(),
    negotiated=st.one_of(st.none(), st.decimals(min_value="1", max_value="2000", places=2)),
    include_cond=st.booleans(),
)
def test_sum_integrity_property(cat, items, premium, negotiated, include_cond) -> None:  # type: ignore[no-untyped-def]
    codes = [i.code for i in cat.items]
    spec = JobSpec(
        inquiry_id="i",
        scope=tuple(
            ScopeItem(code=codes[i % len(codes)], qty=q, conditional=(i % 5 == 0)) for i, q in items
        ),
    )
    quote = price_job(
        spec,
        cat,
        Profile.PREMIUM if premium else Profile.STANDARD,
        quote_id="q",
        negotiated_discount_pln=negotiated,
        include_conditional=include_cond,
    )
    assert quote.total == sum((ln.amount for ln in quote.lines if ln.included), D(0))
    assert quote.total % cat.defaults.total_rounding_pln == 0
    assert all(ln.amount == ln.amount.quantize(D("0.01")) for ln in quote.lines)


def test_materials(cat) -> None:  # type: ignore[no-untyped-def]
    spec = JobSpec(
        inquiry_id="i",
        scope=(
            ScopeItem(code="plytki_podloga", qty=D(10), flags=("pattern_tiles",)),
            ScopeItem(code="plytki_sciana", qty=D(10), flags=("large_format",)),
            ScopeItem(code="gruntowanie", qty=D(20)),
            ScopeItem(code="hydroizolacja", qty=D(10)),
        ),
    )
    m = estimate_materials(spec, cat)
    mc = cat.materials_consumption
    assert m.tiles_to_buy_m2 == D("22.5")  # 10 x 1.15 + 10 x 1.10
    assert m.glue_kg >= 10 * mc.klej_kg_per_m2["up_to_60"] + 10 * mc.klej_kg_per_m2["large_format"]
    assert m.grout_kg >= 20 * mc.fuga_kg_per_m2
    assert m.primer_l >= 20 * mc.grunt_l_per_m2
    assert m.waterproofing_kg >= 10 * mc.hydroizolacja_kg_per_m2
