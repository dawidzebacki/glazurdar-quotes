"""Turn scope items into quantities. All numbers come from geometry, never from the LLM."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from core.catalog.models import Catalog
from core.domain.models import JobSpec, ScopeItem
from core.geometry import RoomGeometry, room_geometry
from core.geometry.rooms import q2

BASES = frozenset(
    {"floor_m2", "ceiling_m2", "walls_m2", "wet_walls_m2", "dry_walls_m2", "perimeter_m", "each"}
)


class QuantityError(ValueError):
    """A scope item has no usable quantity."""


@dataclass(frozen=True)
class ResolvedItem:
    code: str
    qty: Decimal
    flags: tuple[str, ...]
    conditional: bool
    note: str | None
    tile_format: str | None = None


def _pick(geo: RoomGeometry, basis: str) -> Decimal:
    return {
        "floor_m2": geo.floor_m2,
        "ceiling_m2": geo.ceiling_m2,
        "walls_m2": geo.walls_m2,
        "wet_walls_m2": geo.wet_walls_m2,
        "dry_walls_m2": geo.dry_walls_m2,
        "perimeter_m": geo.perimeter_m,
        "each": Decimal(1),
    }[basis]


def resolve_quantities(spec: JobSpec, catalog: Catalog) -> list[ResolvedItem]:
    geos = {r.name: room_geometry(r, catalog.defaults) for r in spec.rooms}
    out: list[ResolvedItem] = []
    for it in spec.scope:
        catalog.item(it.code)  # KeyError on unknown code: fail loudly
        out.append(
            ResolvedItem(
                it.code, _qty(it, geos), it.flags, it.conditional, it.note, it.tile_format
            ),
        )
    return out


def _qty(it: ScopeItem, geos: dict[str, RoomGeometry]) -> Decimal:
    if it.qty is not None:
        return q2(it.qty)
    if it.basis is None:
        raise QuantityError(f"{it.code}: needs qty or basis")
    if it.basis not in BASES:
        raise QuantityError(f"{it.code}: unknown basis {it.basis!r}")
    if it.basis == "each":
        return Decimal(1)
    if it.room is not None:
        if it.room not in geos:
            raise QuantityError(f"{it.code}: unknown room {it.room!r}")
        return _pick(geos[it.room], it.basis)
    return q2(sum((_pick(g, it.basis) for g in geos.values()), Decimal(0)))
