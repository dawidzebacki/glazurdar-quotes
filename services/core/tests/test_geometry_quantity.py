from decimal import Decimal as D
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from core.catalog import load_catalog
from core.domain import JobSpec, Room, ScopeItem, Surface, SurfaceKind
from core.geometry import room_geometry
from core.quantity import QuantityError, resolve_quantities


@pytest.fixture(scope="module")
def cat(example_path: Path):  # type: ignore[no-untyped-def]
    return load_catalog(example_path)


def test_walls_from_dimensions(cat) -> None:  # type: ignore[no-untyped-def]
    g = room_geometry(Room(name="lazienka", length_m=D("2.4"), width_m=D("2")), cat.defaults)
    assert g.floor_m2 == D("4.80")
    assert g.perimeter_m == D("8.80")
    # 8.8 x 2.7 - 1.6 door
    assert g.walls_m2 == D("22.16")
    assert g.wet_walls_m2 + g.dry_walls_m2 == g.walls_m2


def test_floor_only_is_estimated(cat) -> None:  # type: ignore[no-untyped-def]
    g = room_geometry(Room(name="l", floor_area_m2=D("4.79")), cat.defaults)
    assert g.estimated
    assert g.floor_m2 == D("4.79")
    assert g.walls_m2 > 0


def test_explicit_wall_surface_wins(cat) -> None:  # type: ignore[no-untyped-def]
    room = Room(
        name="l", floor_area_m2=D(5), surfaces=(Surface(kind=SurfaceKind.WALL, area_m2=D(12)),)
    )
    assert room_geometry(room, cat.defaults).walls_m2 == D("12.00")


@given(st.decimals(min_value="0.5", max_value="60", places=2))
def test_geometry_never_negative(area: D) -> None:
    from core.catalog.models import Defaults

    d = Defaults(
        wall_height_m=D("2.7"),
        door_opening_m2=D("1.6"),
        tile_waste_pct=D(10),
        tile_waste_pct_pattern=D(15),
        total_rounding_pln=D(50),
    )
    g = room_geometry(Room(name="x", floor_area_m2=area), d)
    assert g.walls_m2 >= 0 and g.dry_walls_m2 >= 0 and g.perimeter_m > 0


def test_quantity_from_basis_and_explicit(cat) -> None:  # type: ignore[no-untyped-def]
    spec = JobSpec(
        inquiry_id="i",
        rooms=(Room(name="l", length_m=D("2.4"), width_m=D(2)),),
        scope=(
            ScopeItem(code="plytki_podloga", room="l", basis="floor_m2"),
            ScopeItem(code="listwy_mdf", qty=D("12.5")),
            ScopeItem(code="stelaz_wc", basis="each"),
        ),
    )
    q = {r.code: r.qty for r in resolve_quantities(spec, cat)}
    assert q == {"plytki_podloga": D("4.80"), "listwy_mdf": D("12.50"), "stelaz_wc": D(1)}


@pytest.mark.parametrize(
    "item",
    [
        ScopeItem(code="gladz"),  # no qty, no basis
        ScopeItem(code="gladz", basis="volume_m3"),
        ScopeItem(code="gladz", basis="floor_m2", room="nope"),
    ],
)
def test_quantity_errors(cat, item: ScopeItem) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(QuantityError):
        resolve_quantities(JobSpec(inquiry_id="i", scope=(item,)), cat)


def test_unknown_catalog_code_fails(cat) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(KeyError):
        resolve_quantities(
            JobSpec(inquiry_id="i", scope=(ScopeItem(code="nie_ma", qty=D(1)),)), cat
        )


def test_tiled_walls_given_override_default_share(cat) -> None:  # type: ignore[no-untyped-def]
    room = Room(
        name="l",
        length_m=D("2.4"),
        width_m=D("2"),
        tiled_walls_m=(D("2"), D("1.8")),
    )
    g = room_geometry(room, cat.defaults)
    assert g.wet_walls_m2 == D("10.26")  # (2 + 1.8) x 2.7
    assert g.wet_walls_m2 + g.dry_walls_m2 == g.walls_m2
    assert g.ceiling_m2 == g.floor_m2


def test_floor_only_uses_aspect_1_3(cat) -> None:  # type: ignore[no-untyped-def]
    g = room_geometry(Room(name="l", floor_area_m2=D("5.2")), cat.defaults)
    # short = 2.0, long = 2.6 -> perimeter 9.2
    assert g.perimeter_m == D("9.20")
