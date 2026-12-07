"""Recompute a number the model derived from numbers that stand in the text. Pure, no LLM.

The model must not do arithmetic (hard rule 1). When it did, and the result can be rebuilt from
numbers in the inquiry with the same formulas the geometry module uses, core computes the value
itself and the model's number is thrown away. A number that cannot be rebuilt stays a violation.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from core.catalog.models import Defaults
from core.geometry.rooms import q2

MAX_DIMENSION_M = Decimal(50)  # a single dimension above this is not a room side
MIN_DIMENSION_M = Decimal("0.3")  # below this it is a thickness or a width, not a room side
MIN_TARGET = Decimal("1.5")  # a quantity near 1 is a model default, not a result
ABS_TOL = Decimal("0.051")  # the model rounds to one decimal
REL_TOL = Decimal("0.005")


@dataclass(frozen=True)
class Derived:
    value: Decimal
    formula: str


def _fmt(x: Decimal) -> str:
    return f"{x.normalize():f}"


def derive_from_text(
    numbers: Iterable[Decimal], target: Decimal, defaults: Defaults
) -> Derived | None:
    """The closest simple formula over text numbers (metres or centimetres) that gives `target`.

    Formulas, in this order on ties: area a x b, sum a + b, perimeter 2(a + b),
    area minus a door, walls 2(a + b) x height minus a door. Height is the catalog default or a
    text number between 2 and 3.5 m.
    """
    if target < MIN_TARGET:
        return None
    pool: set[Decimal] = set()
    for n in numbers:
        for s in (Decimal(1), Decimal("0.01")):
            v = n * s
            if MIN_DIMENSION_M <= v <= MAX_DIMENSION_M:
                pool.add(v)
    dims = sorted(pool)
    heights = sorted(
        {defaults.wall_height_m} | {v for v in dims if Decimal(2) <= v <= Decimal("3.5")}
    )
    door = defaults.door_opening_m2
    tol = max(ABS_TOL, target * REL_TOL)

    best: tuple[Decimal, int, Derived] | None = None

    def consider(rank: int, value: Decimal, formula: str) -> None:
        nonlocal best
        diff = abs(value - target)
        if diff <= tol and (best is None or (diff, rank) < (best[0], best[1])):
            best = (diff, rank, Derived(q2(value), formula))

    for i, a in enumerate(dims):
        for b in dims[i:]:
            consider(0, a * b, f"{_fmt(a)} x {_fmt(b)}")
            consider(1, a + b, f"{_fmt(a)} + {_fmt(b)}")
            consider(2, 2 * (a + b), f"2 x ({_fmt(a)} + {_fmt(b)})")
            consider(3, a * b - door, f"{_fmt(a)} x {_fmt(b)} - door {_fmt(door)}")
            for h in heights:
                consider(
                    4,
                    2 * (a + b) * h - door,
                    f"2 x ({_fmt(a)} + {_fmt(b)}) x {_fmt(h)} - door {_fmt(door)}",
                )
    return None if best is None else best[2]
