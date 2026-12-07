from decimal import Decimal as D

from core.catalog import load_catalog
from core.geometry import derive_from_text


def test_derive_from_text_formulas(example_path) -> None:  # type: ignore[no-untyped-def]
    d = load_catalog(example_path).defaults
    got = derive_from_text([D("2.5"), D("1.9")], D("4.8"), d)
    assert got is not None and got.value == D("4.75") and got.formula == "1.9 x 2.5"
    assert derive_from_text([D("2.5"), D("1.9")], D("40"), d) is None
    cm = derive_from_text([D(250), D(190)], D("4.75"), d)  # centimetres
    assert cm is not None and cm.value == D("4.75")


def test_derive_walls_minus_door_uses_catalog_defaults(example_path) -> None:  # type: ignore[no-untyped-def]
    d = load_catalog(example_path).defaults
    want = 2 * (D(3) + D(4)) * d.wall_height_m - d.door_opening_m2
    got = derive_from_text([D(3), D(4)], want, d)
    assert got is not None and got.value == want.quantize(D("0.01"))
    assert "door" in got.formula


def test_prefers_the_closest_formula(example_path) -> None:  # type: ignore[no-untyped-def]
    d = load_catalog(example_path).defaults
    got = derive_from_text([D(2), D(2)], D(4), d)  # 2 x 2 = 4 and 2 + 2 = 4: area first
    assert got is not None and got.formula == "2 x 2"
