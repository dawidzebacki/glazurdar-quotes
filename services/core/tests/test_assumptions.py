from decimal import Decimal as D

from core.assumptions import Signal, apply_rules
from core.domain import JobSpec, Room


def _spec(*signals: Signal, scope=()) -> JobSpec:  # type: ignore[no-untyped-def]
    return JobSpec(
        inquiry_id="i",
        rooms=(Room(name="l", floor_area_m2=D("4.8")),),
        scope=scope,
        signals=tuple(s.value for s in signals),
    )


def _codes(spec: JobSpec) -> list[str]:
    return [i.code for i in spec.scope]


def test_old_building_adds_demolition() -> None:
    out = apply_rules(_spec(Signal.OLD_BUILDING))
    assert {"skuwanie_plytek", "wywoz_gruzu", "przygotowanie_scian"} <= set(_codes(out))
    assert any(a.code == "old_building_demolition" for a in out.assumptions)


def test_developer_state_no_demolition() -> None:
    out = apply_rules(_spec(Signal.DEVELOPER_STATE))
    assert "skuwanie_plytek" not in _codes(out)
    assert "gruntowanie" in _codes(out)


def test_pipes_hidden_vs_unknown() -> None:
    assert "punkt_wodkan" not in _codes(apply_rules(_spec(Signal.PIPES_HIDDEN)))
    assert "punkt_wodkan" in _codes(apply_rules(_spec(Signal.PIPES_UNKNOWN)))


def test_walk_in_shower_adds_falls_and_waterproofing() -> None:
    out = apply_rules(_spec(Signal.WALK_IN_SHOWER, Signal.WATERPROOFING_UNSPECIFIED))
    assert {"spadki_prysznic", "hydroizolacja"} <= set(_codes(out))
    # floor + wet zone, and not duplicated by the two rules that both want it
    assert _codes(out).count("hydroizolacja") == 2


def test_linear_drain_adds_drain() -> None:
    assert "odplyw_liniowy" in _codes(apply_rules(_spec(Signal.LINEAR_DRAIN)))


def test_wooden_stairs() -> None:
    assert "zabezpieczenie_schodow" in _codes(apply_rules(_spec(Signal.WOODEN_STAIRS)))


def test_modifier_flags_on_tiles() -> None:
    from core.domain import ScopeItem

    tiles = (ScopeItem(code="plytki_podloga", basis="floor_m2"),)
    out = apply_rules(_spec(Signal.LONG_SIDE_100, Signal.HERRINGBONE, scope=tiles))
    assert set(out.scope[0].flags) == {"large_format", "pattern_tiles"}


def test_idempotent() -> None:
    once = apply_rules(_spec(Signal.OLD_BUILDING, Signal.WALK_IN_SHOWER, Signal.PIPES_UNKNOWN))
    assert apply_rules(once) == once


def test_client_item_not_duplicated() -> None:
    from core.domain import ScopeItem

    own = (ScopeItem(code="hydroizolacja", room="l", basis="floor_m2"),)
    out = apply_rules(_spec(Signal.WALK_IN_SHOWER, scope=own))
    # the client item wins, rules do not add the same code again
    assert _codes(out).count("hydroizolacja") == 1


def test_assumption_text_has_no_profile_words() -> None:
    out = apply_rules(_spec(*Signal))
    for a in out.assumptions:
        assert "premium" not in a.text.lower() and "standard" not in a.text.lower()


def _points(spec: JobSpec) -> D | None:
    return next(i.qty for i in spec.scope if i.code == "punkt_wodkan")


def test_plumbing_points_developer_state_is_one() -> None:
    out = apply_rules(
        _spec(Signal.PIPES_UNKNOWN, Signal.DEVELOPER_STATE, Signal.DEVICE_WC, Signal.DEVICE_SINK)
    )
    assert _points(out) == 1


def test_plumbing_points_one_per_wet_device_otherwise() -> None:
    out = apply_rules(
        _spec(
            Signal.PIPES_UNKNOWN,
            Signal.DEVICE_WC,
            Signal.DEVICE_SINK,
            Signal.DEVICE_SHOWER_OR_TUB,
            Signal.DEVICE_WASHER,
        )
    )
    assert _points(out) == 4
    assert _points(apply_rules(_spec(Signal.PIPES_UNKNOWN))) == 1  # no device info: at least 1


# --- rules from the label review (2026-12-07) ---------------------------------------------------


def _item(out: JobSpec, code: str):  # type: ignore[no-untyped-def]
    return next(i for i in out.scope if i.code == code)


def _rules(out: JobSpec) -> set[str]:
    return {a.code for a in out.assumptions}


def test_full_tiling_is_the_default_when_height_is_not_stated() -> None:
    from core.domain import ScopeItem

    walls = (
        ScopeItem(code="plytki_podloga", basis="floor_m2"),
        ScopeItem(code="plytki_sciana", basis="wet_walls_m2"),
    )
    out = apply_rules(_spec(Signal.TILES_TO_CEILING_UNSPECIFIED, scope=walls))
    assert _item(out, "plytki_sciana").basis == "walls_m2"  # all walls, not the wet zone only
    assert "full_tiling_default" in _rules(out) and "tiles_height" not in _rules(out)
    # an explicit quantity from the client is never changed
    own = (ScopeItem(code="plytki_sciana", qty=D("12")),)
    assert _item(
        apply_rules(_spec(Signal.TILES_TO_CEILING_UNSPECIFIED, scope=own)), "plytki_sciana"
    ).qty == D("12")
    # no wall tiles listed but floor tiles are: walls are added
    only_floor = (ScopeItem(code="plytki_podloga", basis="floor_m2"),)
    out2 = apply_rules(_spec(Signal.TILES_TO_CEILING_UNSPECIFIED, scope=only_floor))
    assert _item(out2, "plytki_sciana").basis == "walls_m2"
    # the client said otherwise: the signal is not set, nothing changes
    assert "full_tiling_default" not in _rules(apply_rules(_spec(scope=walls)))


def test_wall_hung_wc_by_default() -> None:
    out = apply_rules(_spec(Signal.DEVICE_WC))
    assert {"stelaz_wc", "zabudowa_plyty"} <= set(_codes(out)) and "wc_frame_default" in _rules(out)
    standing = apply_rules(_spec(Signal.DEVICE_WC, Signal.WC_FLOOR_STANDING))
    assert "stelaz_wc" not in _codes(standing) and "wc_frame_default" not in _rules(standing)
    assert "stelaz_wc" not in _codes(apply_rules(_spec()))  # no WC in the job


def test_area_without_unit_is_floor_m2() -> None:
    out = apply_rules(_spec(Signal.AREA_WITHOUT_UNIT))
    a = next(a for a in out.assumptions if a.code == "area_interpretation")
    assert "4,8 m2" in a.text and "podłogi" in a.text


def test_full_renovation_in_old_building_replaces_pipes_per_device() -> None:
    out = apply_rules(
        _spec(
            Signal.OLD_BUILDING,
            Signal.FULL_RENOVATION,
            Signal.PIPES_UNKNOWN,
            Signal.DEVICE_WC,
            Signal.DEVICE_SINK,
            Signal.DEVICE_SHOWER_OR_TUB,
        )
    )
    assert _item(out, "punkt_wodkan").qty == D(3)
    assert "pipes_replace_full_reno" in _rules(out) and "pipes_chasing" not in _rules(out)
    assert [i.code for i in out.scope].count("punkt_wodkan") == 1
    # same signals without full renovation: the old chasing rule
    plain = apply_rules(_spec(Signal.OLD_BUILDING, Signal.PIPES_UNKNOWN, Signal.DEVICE_WC))
    assert "pipes_chasing" in _rules(plain) and "pipes_replace_full_reno" not in _rules(plain)
    # full renovation in a new building does not replace pipes
    new = apply_rules(_spec(Signal.DEVELOPER_STATE, Signal.FULL_RENOVATION, Signal.DEVICE_WC))
    assert "pipes_replace_full_reno" not in _rules(new)


def test_developer_state_plasters_untiled_walls_and_corrects_one_point() -> None:
    out = apply_rules(_spec(Signal.DEVELOPER_STATE, Signal.DEVICE_WC, Signal.DEVICE_SINK))
    assert _item(out, "gladz").basis == "dry_walls_m2"
    assert _item(out, "punkt_wodkan").qty == D(1)  # one correction, not one per device
    assert {"developer_plaster", "developer_plumbing"} <= _rules(out)
    hidden = apply_rules(_spec(Signal.DEVELOPER_STATE, Signal.PIPES_HIDDEN))
    assert _item(hidden, "punkt_wodkan").qty == D(1)
    old = apply_rules(_spec(Signal.OLD_BUILDING))
    assert "gladz" not in _codes(old) and "developer_plaster" not in _rules(old)


def test_glued_vinyl_gets_screed_and_a_cheaper_variant() -> None:
    from core.domain import ScopeItem

    vinyl = (ScopeItem(code="winyl_klejony", qty=D("40.6"), room="l"),)
    out = apply_rules(_spec(scope=vinyl))
    w = _item(out, "wylewka")
    assert w.qty == D("40.6") and w.room == "l"
    assert [(v.recommended, v.cheaper) for v in out.variants] == [("wylewka", "posadzka_szpachla")]
    assert "vinyl_substrate" in _rules(out)
    assert apply_rules(out) == out  # idempotent
    # the client or extractor already chose a preparation: kept, no second line
    chosen = apply_rules(_spec(scope=vinyl + (ScopeItem(code="posadzka_szpachla", qty=D("40.6")),)))
    assert "wylewka" not in _codes(chosen) and not chosen.variants
    # screed already listed: no duplicate, but the cheaper variant is still offered
    listed = apply_rules(_spec(scope=vinyl + (ScopeItem(code="wylewka", qty=D("40.6")),)))
    assert _codes(listed).count("wylewka") == 1 and listed.variants


def test_variant_is_priced_beside_the_total_not_in_it(example_path) -> None:  # type: ignore[no-untyped-def]
    from core.catalog import load_catalog
    from core.domain import Profile, ScopeItem
    from core.pricing import price_job

    cat = load_catalog(example_path)
    spec = apply_rules(_spec(scope=(ScopeItem(code="winyl_klejony", qty=D("10"), room="l"),)))
    q = price_job(spec, cat, Profile.STANDARD, quote_id="v")
    assert "posadzka_szpachla" not in {ln.code for ln in q.lines}
    v = q.variants[0]
    assert v.recommended_amount - v.cheaper_amount == v.saving
    assert v.cheaper_amount == D("10") * cat.item("posadzka_szpachla").standard
    assert q.total == sum((ln.amount for ln in q.lines if ln.included), D(0))
