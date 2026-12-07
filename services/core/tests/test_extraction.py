from decimal import Decimal
from pathlib import Path

import pytest

from core.catalog import load_catalog
from core.llm import (
    ExtractionError,
    ExtractionResult,
    FakeProvider,
    check_numbers_grounded,
    extract_jobspec,
    to_jobspec,
)
from core.llm.extraction import ExtItem, ExtRoom, build_system_prompt
from core.privacy import PIILeakError


@pytest.fixture(scope="module")
def cat(example_path: Path):  # type: ignore[no-untyped-def]
    return load_catalog(example_path)


TEXT = "Łazienka 2,4 x 2,0 m, płytki 60x60, listwy 12 mb."


def _res(**kw) -> ExtractionResult:  # type: ignore[no-untyped-def]
    base = {
        "rooms": [ExtRoom(name="l", length_m=2.4, width_m=2.0)],
        "scope": [ExtItem(code="plytki_podloga", room="l", basis="floor_m2")],
        "signals": ["building:developer_state"],
    }
    base.update(kw)
    return ExtractionResult(**base)


def test_valid_extraction_roundtrip(cat) -> None:  # type: ignore[no-untyped-def]
    spec, _ = extract_jobspec(TEXT, cat, FakeProvider(lambda _: _res()), "i1")
    assert spec.rooms[0].length_m == Decimal("2.4") and spec.scope[0].basis == "floor_m2"


def test_number_guard_flags_computed_values(cat) -> None:  # type: ignore[no-untyped-def]
    # 4.8 = 2.4 x 2.0 is a computed area, not in the text
    res = _res(rooms=[ExtRoom(name="l", floor_area_m2=4.8)])
    assert check_numbers_grounded(TEXT, res)
    with pytest.raises(ExtractionError, match="number guard"):  # guard v1 rejects
        extract_jobspec(TEXT, cat, FakeProvider(lambda _: res), "i", guard="v1")


def test_number_guard_accepts_cm_and_comma() -> None:
    res = _res(rooms=[ExtRoom(name="l", length_m=2.41, width_m=2.13)])
    assert not check_numbers_grounded("łazienka 241 x 213 cm", res)
    assert not check_numbers_grounded("łazienka 2,41 x 2,13 m", res)


@pytest.mark.parametrize(
    "bad",
    [
        {"scope": [ExtItem(code="nie_ma", basis="each")]},
        {"scope": [ExtItem(code="gladz")]},  # no qty and no basis
        {"scope": [ExtItem(code="gladz", basis="volume")]},
        {"scope": [ExtItem(code="gladz", basis="each", flags=["bogus"])]},
        {"scope": [ExtItem(code="gladz", basis="each", room="x")]},
        {"signals": ["made:up"]},
    ],
)
def test_invalid_output_rejected(cat, bad) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(ExtractionError):
        to_jobspec(_res(**bad), cat, "i")


def test_unredacted_text_never_reaches_provider(cat) -> None:  # type: ignore[no-untyped-def]
    called = []
    prov = FakeProvider(lambda t: called.append(t) or _res())  # type: ignore[func-returns-value]
    with pytest.raises(PIILeakError):
        extract_jobspec("tel 601 222 333", cat, prov, "i")
    assert not called


def test_system_prompt_lists_catalog_and_has_no_placeholders(cat) -> None:  # type: ignore[no-untyped-def]
    p = build_system_prompt(cat)
    assert "{{" not in p
    assert "hydroizolacja" in p and "building:developer_state" in p and "large_format" in p


def test_number_words_are_grounded() -> None:
    res = _res(rooms=[], scope=[ExtItem(code="punkt_el_przerobka", qty=3, basis=None)])
    assert not check_numbers_grounded("trzy punkty elektryczne", res)
    assert check_numbers_grounded("kilka punktów", res)


def test_rate_queries_are_validated_and_kept(cat) -> None:  # type: ignore[no-untyped-def]
    from core.llm.extraction import ExtRateQuery

    ok = to_jobspec(_res(rate_queries=[ExtRateQuery(code="malowanie_2x")]), cat, "i")
    assert ok.rate_queries == ("malowanie_2x",)
    with pytest.raises(ExtractionError):
        to_jobspec(_res(rate_queries=[ExtRateQuery(code="nie_ma")]), cat, "i")


def test_zero_placeholders_become_none(cat) -> None:  # type: ignore[no-untyped-def]
    res = _res(
        rooms=[ExtRoom(name="l", floor_area_m2=0.0, length_m=2.4)],
        scope=[ExtItem(code="plytki_podloga", qty=0.0, basis="floor_m2", room="l")],
    )
    spec, _ = extract_jobspec(TEXT, cat, FakeProvider(lambda _: res), "i")
    assert spec.rooms[0].floor_area_m2 is None
    assert spec.scope[0].qty is None and spec.scope[0].basis == "floor_m2"


# --- validator v2 -------------------------------------------------------------------------


def test_v2_room_match_ignores_case_and_diacritics(cat) -> None:  # type: ignore[no-untyped-def]
    res = _res(
        rooms=[ExtRoom(name="Łazienka")],
        scope=[ExtItem(code="gladz", basis="walls_m2", room="lazienka")],
    )
    spec, _ = extract_jobspec("x", cat, FakeProvider(lambda _: res), "i", "v2")
    assert spec.scope[0].room == "Łazienka" and not spec.unmapped_items
    with pytest.raises(ExtractionError, match="unknown room"):  # v1 keeps rejecting
        extract_jobspec("x", cat, FakeProvider(lambda _: res), "i", "v1")


def test_v2_qty_one_passes_for_count_units_only(cat) -> None:  # type: ignore[no-untyped-def]
    one = _res(
        rooms=[],
        scope=[
            ExtItem(code="stelaz_wc", qty=1),  # szt
            ExtItem(code="montaz_kabiny", qty=1),  # szt
        ],
    )
    assert not check_numbers_grounded("stelaż WC i kabina", one, cat)
    assert check_numbers_grounded("stelaż WC i kabina", one)  # v1: rejected
    m2 = _res(rooms=[], scope=[ExtItem(code="gladz", qty=1)])  # m2: still needs the text
    assert check_numbers_grounded("gładź", m2, cat)
    two = _res(rooms=[], scope=[ExtItem(code="stelaz_wc", qty=2)])
    assert check_numbers_grounded("stelaż WC", two, cat)  # 2 is not in the text


def test_v2_moves_invented_entries_to_unmapped(cat) -> None:  # type: ignore[no-untyped-def]
    from core.llm.extraction import ExtRateQuery, invalid_entries

    res = _res(
        scope=[
            ExtItem(code="plytki_podloga", basis="floor_m2", room="l"),
            ExtItem(code="montaz_wc", basis="each"),  # invented code
            ExtItem(code="gladz", basis="szt"),  # invented basis
            ExtItem(code="lampa", basis="each", flags=["bogus"]),  # invented flag
            ExtItem(code="stelaz_wc", basis="each", room="nowhere"),  # unknown room
            ExtItem(code="odplyw_liniowy"),  # no qty, no basis
        ],
        signals=["building:developer_state", "made:up"],
        rate_queries=[ExtRateQuery(code="nie_ma")],
        unmapped=["wymiana okien"],
    )
    spec, _ = extract_jobspec(TEXT, cat, FakeProvider(lambda _: res), "i", "v2")
    assert [i.code for i in spec.scope] == ["plytki_podloga", "lampa", "stelaz_wc"]
    assert spec.scope[1].flags == () and spec.scope[2].room is None
    assert spec.signals == ("building:developer_state",) and spec.rate_queries == ()
    inv = invalid_entries(spec.unmapped_items)
    assert sorted(inv) == sorted(
        [
            "code:montaz_wc",
            "basis:gladz:szt",
            "flag:lampa:bogus",
            "room:stelaz_wc:nowhere",
            "qty_or_basis:odplyw_liniowy",
            "signal:made:up",
            "rate_query:nie_ma",
        ]
    )
    assert "model:wymiana okien" in spec.unmapped_items  # kept, but not counted as an error


def test_v2_number_guard_still_rejects_what_cannot_be_rebuilt(cat) -> None:  # type: ignore[no-untyped-def]
    res = _res(rooms=[ExtRoom(name="l", floor_area_m2=17.3)])  # no formula over the text gives it
    with pytest.raises(ExtractionError, match=r"number guard.*\[invented\]"):
        extract_jobspec(TEXT, cat, FakeProvider(lambda _: res), "i", "v2", guard="v2")


# --- number guard v2: derived numbers --------------------------------------------------------


def test_guard_v2_recomputes_a_derived_area_and_keeps_the_trace(cat) -> None:  # type: ignore[no-untyped-def]
    # The model rounded 2.4 x 2.0 = 4.80 to 4.8. Not in the text, but rebuildable from it.
    res = _res(rooms=[ExtRoom(name="l", floor_area_m2=4.8)])
    spec, cleaned = extract_jobspec(TEXT, cat, FakeProvider(lambda _: res), "i")
    assert spec.rooms[0].floor_area_m2 == Decimal("4.80")
    assert spec.derived and "2 x 2.4" in spec.derived[0] and "by core" in spec.derived[0]
    assert cleaned.rooms[0].floor_area_m2 == 4.8


@pytest.mark.parametrize(
    ("text", "model", "expected", "formula"),
    [
        ("Łazienka 2,5 m na 1,9 m", 4.8, "4.75", "1.9 x 2.5"),  # product, model rounded
        ("Łazienka 2,5 m na 1,9 m", 8.8, "8.80", "2 x (1.9 + 2.5)"),  # perimeter
        ("Pokój 3 m i 4 m", 7.0, "7.00", "3 + 4"),  # sum
        ("Pokój 3 m i 4 m", 12.0, "12.00", "3 x 4"),  # product
        ("Pokój 3 m i 4 m, wys. 2,5", 33.4, "33.40", "- door"),  # walls minus the door
    ],
)
def test_guard_v2_derives_computed_numbers(cat, text, model, expected, formula) -> None:  # type: ignore[no-untyped-def]
    res = _res(rooms=[ExtRoom(name="l", floor_area_m2=model)], scope=[])
    spec, _ = extract_jobspec(text, cat, FakeProvider(lambda _: res), "i")
    assert spec.rooms[0].floor_area_m2 == Decimal(expected)
    assert formula in spec.derived[0]
    with pytest.raises(ExtractionError):  # the same answer under guard v1 is a violation
        extract_jobspec(text, cat, FakeProvider(lambda _: res), "i", guard="v1")


def test_guard_v2_replaces_the_models_number_with_core_value(cat) -> None:  # type: ignore[no-untyped-def]
    res = _res(rooms=[ExtRoom(name="l", floor_area_m2=4.79)], scope=[])  # model off by 0.04
    spec, _ = extract_jobspec("Łazienka 2,4 x 2,0 m", cat, FakeProvider(lambda _: res), "i")
    assert spec.rooms[0].floor_area_m2 == Decimal("4.80")  # core value, not 4.79


def test_guard_v2_does_not_derive_from_far_off_numbers(cat) -> None:  # type: ignore[no-untyped-def]
    res = _res(rooms=[ExtRoom(name="l", floor_area_m2=5.6)], scope=[])  # 2.4 x 2.0 = 4.8, not 5.6
    with pytest.raises(ExtractionError, match="number guard"):
        extract_jobspec("Łazienka 2,4 x 2,0 m", cat, FakeProvider(lambda _: res), "i")


# --- violation categories ---------------------------------------------------------------------


def test_classify_violation() -> None:
    from core.llm.extraction import classify_violation

    text = "Łazienka 2,5 m na 1,9 m, wysokość 2,7"
    assert classify_violation(text, "l.floor_area_m2", 4.75) == "computed"  # 2.5 * 1.9
    assert classify_violation(text, "l.floor_area_m2", 8.8) == "computed"  # perimeter 2*(2.5+1.9)
    assert classify_violation(text, "stelaz_wc.qty", 3.0) == "counted"
    assert classify_violation(text, "gladz.qty", 37.0) == "invented"
    assert classify_violation(text, "l.length_m", 9.9) == "invented"


def test_guard_messages_carry_category(cat) -> None:  # type: ignore[no-untyped-def]
    from core.llm.extraction import violation_category

    res = _res(rooms=[ExtRoom(name="l", floor_area_m2=4.75)])
    msgs = check_numbers_grounded("2,5 m na 1,9 m", res, cat)
    assert msgs and violation_category(msgs[0]) == "computed"


def test_prompt_v4_lists_new_rules_and_keeps_older_versions(cat) -> None:  # type: ignore[no-untyped-def]
    v4 = build_system_prompt(cat, "extract.v4")
    assert "open_questions" in v4 and "wc:floor_standing" in v4 and "scope:full_renovation" in v4
    assert "open_questions" not in build_system_prompt(cat, "extract.v2")  # released: unchanged
    assert "{{" not in v4


def test_open_questions_reach_the_spec(cat) -> None:  # type: ignore[no-untyped-def]
    res = _res(open_questions=["Czy jest winda?", " ", "Czy jest winda?"])
    spec, _ = extract_jobspec(TEXT, cat, FakeProvider(lambda _: res), "i")
    assert spec.open_questions == ("Czy jest winda?",)


def test_guard_v2_does_not_derive_defaults_counts_or_invented_codes(cat) -> None:  # type: ignore[no-untyped-def]
    text = "Balkon 0,8 x 1,2 m, szerokość 4 cm, 30 sztuk"
    # a lone 1.0 on an m2 item is a model default: no formula may turn it into 0.96
    res = _res(rooms=[], scope=[ExtItem(code="balkon_komplet", qty=1.0)])
    with pytest.raises(ExtractionError, match="balkon_komplet"):
        extract_jobspec(text, cat, FakeProvider(lambda _: res), "i")
    # counted items (szt) are never derived: 3 stays a violation, 1 passes
    res = _res(rooms=[], scope=[ExtItem(code="stelaz_wc", qty=3.0)])
    with pytest.raises(ExtractionError, match=r"stelaz_wc.*\[counted\]"):
        extract_jobspec("stelaż WC", cat, FakeProvider(lambda _: res), "i")
    # numbers of an invented code do not reject the extraction: the item goes to unmapped_items
    res = _res(
        rooms=[], scope=[ExtItem(code="nisza_led", qty=1.04), ExtItem(code="gladz", qty=6.0)]
    )
    spec, _ = extract_jobspec("ściana 1,2 x 5 m", cat, FakeProvider(lambda _: res), "i")
    assert [i.code for i in spec.scope] == ["gladz"] and "code:nisza_led" in spec.unmapped_items
    assert spec.scope[0].qty == Decimal("6.00") and "1.2 x 5" in spec.derived[0]
