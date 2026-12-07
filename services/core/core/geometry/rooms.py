"""Areas from room dimensions. Pure, no LLM.

walls = perimeter x height - door opening. If only the floor area is known, the room is
assumed to be a rectangle with a fixed aspect ratio (a by-eye estimate, flagged `estimated`).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from core.catalog.models import Defaults
from core.domain.models import Room, SurfaceKind

CENT = Decimal("0.01")

# TODO(Dariusz): confirm both placeholders. They are rules of thumb, not catalog facts.
ASPECT_RATIO = Decimal("1.3")  # long side / short side when only the floor area is given
# Default share of tiled walls, used only when the client did not say which walls get tiles.
WET_ZONE_WALL_SHARE = Decimal("0.5")


def q2(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class RoomGeometry:
    floor_m2: Decimal
    perimeter_m: Decimal
    walls_m2: Decimal
    wet_walls_m2: Decimal  # tiled walls (shower zone)
    ceiling_m2: Decimal
    dry_walls_m2: Decimal
    estimated: bool  # True when perimeter or walls were not given and came from a rule


def _isqrt_dec(x: Decimal) -> Decimal:
    return x.sqrt()


def room_geometry(room: Room, defaults: Defaults) -> RoomGeometry:
    estimated = False
    length, width = room.length_m, room.width_m

    if room.floor_area_m2 is not None:
        floor = room.floor_area_m2
    elif length is not None and width is not None:
        floor = length * width
    else:
        floor = sum((s.area_m2 for s in room.surfaces if s.kind is SurfaceKind.FLOOR), Decimal(0))

    if length is not None and width is not None:
        perimeter = 2 * (length + width)
    elif floor > 0:
        short = _isqrt_dec(floor / ASPECT_RATIO)
        perimeter = 2 * (short + short * ASPECT_RATIO)
        estimated = True
    else:
        perimeter = Decimal(0)

    given_walls = sum((s.area_m2 for s in room.surfaces if s.kind is SurfaceKind.WALL), Decimal(0))
    if given_walls > 0:
        walls = given_walls
    else:
        height = room.height_m if room.height_m is not None else defaults.wall_height_m
        walls = max(Decimal(0), perimeter * height - defaults.door_opening_m2)
        estimated = True

    if room.tiled_walls_m:
        height = room.height_m if room.height_m is not None else defaults.wall_height_m
        wet = min(walls, sum(room.tiled_walls_m, Decimal(0)) * height)
    else:
        wet = walls * WET_ZONE_WALL_SHARE
    return RoomGeometry(
        floor_m2=q2(floor),
        perimeter_m=q2(perimeter),
        walls_m2=q2(walls),
        wet_walls_m2=q2(wet),
        ceiling_m2=q2(floor),
        dry_walls_m2=q2(walls - wet),
        estimated=estimated,
    )
