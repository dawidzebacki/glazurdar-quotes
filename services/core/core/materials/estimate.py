"""Rough consumption estimates per m2 (glue, grout, primer, waterproofing, tiles to buy).

Values come from the rates file. Later they are replaced by data-sheet values (RAG).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal

from core.catalog.models import Catalog
from core.domain.models import JobSpec
from core.quantity import resolve_quantities

TENTH = Decimal("0.1")


def _up(x: Decimal) -> Decimal:
    return x.quantize(TENTH, rounding=ROUND_CEILING)


@dataclass(frozen=True)
class MaterialsEstimate:
    tiles_to_buy_m2: Decimal  # includes waste
    glue_kg: Decimal
    grout_kg: Decimal
    primer_l: Decimal
    waterproofing_kg: Decimal


def estimate_materials(spec: JobSpec, catalog: Catalog) -> MaterialsEstimate:
    d, mc = catalog.defaults, catalog.materials_consumption
    tiles = glue = grout = primer = water = Decimal(0)
    for r in resolve_quantities(spec, catalog):
        if r.code in ("plytki_podloga", "plytki_sciana"):
            waste = d.tile_waste_pct_pattern if "pattern_tiles" in r.flags else d.tile_waste_pct
            buy = r.qty * (1 + waste / 100)
            tiles += buy
            glue_key = "large_format" if "large_format" in r.flags else "up_to_60"
            glue += r.qty * mc.klej_kg_per_m2[glue_key]
            grout += r.qty * mc.fuga_kg_per_m2
        elif r.code == "gruntowanie":
            primer += r.qty * mc.grunt_l_per_m2
        elif r.code == "hydroizolacja":
            water += r.qty * mc.hydroizolacja_kg_per_m2
    return MaterialsEstimate(_up(tiles), _up(glue), _up(grout), _up(primer), _up(water))
