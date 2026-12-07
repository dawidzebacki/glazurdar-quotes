"""Catalog models: the shape of the rates file."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from core.domain.models import Unit

Pos = Annotated[Decimal, Field(gt=0)]


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ProfileDef(_Model):
    multiplier: Pos


class Defaults(_Model):
    wall_height_m: Pos
    door_opening_m2: Pos
    tile_waste_pct: Annotated[Decimal, Field(ge=0, le=100)]
    tile_waste_pct_pattern: Annotated[Decimal, Field(ge=0, le=100)]
    total_rounding_pln: Pos
    # "down" (default): never above the exact sum, in the client's favour. "nearest" is legacy.
    total_rounding_mode: Literal["down", "nearest"] = "down"


class VolumeDiscount(_Model):
    labour_above: Pos
    pct: Annotated[Decimal, Field(gt=0, lt=100)]


class Discounts(_Model):
    volume: tuple[VolumeDiscount, ...] = ()


class Logistics(_Model):
    per_trip_pln: Pos
    trips_rule: str
    confirm: bool = False


class Travel(_Model):
    """Travel to the site. Included in the rates inside `included_regions`.

    Outside them a flat amount per working day applies. Not priced yet: the amount is open
    (TODO(Dariusz)) and reference prices do not include it.
    """

    included_regions: tuple[str, ...]
    outside_flat_per_work_day_pln: Annotated[Decimal, Field(ge=0)] | None = None
    confirm: bool = False
    note: str | None = None


class MaterialsPolicy(_Model):
    settled_by_receipts: bool
    store_discount_pct: Annotated[Decimal, Field(ge=0, le=100)]


class Modifier(_Model):
    applies_to: tuple[str, ...] = Field(min_length=1)  # item categories
    when: str
    factor: Pos
    confirm: bool = False


class Item(_Model):
    code: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(min_length=1)
    unit: Unit
    standard: Pos
    category: str | None = None
    # `observed` and `market` are free-form notes. They exist only in the private file.
    observed: tuple[int | float | str, ...] = ()
    market: str | None = None
    note: str | None = None
    confirm: bool = False
    # Client-facing phrases for the Fixly message. All optional, Polish.
    client_short_name: str | None = None  # nominative: "szlif i szpachlowanie"
    client_short_name_acc: str | None = None  # accusative: "wylewkę samopoziomującą"
    option_phrase: str | None = None  # "zamontować zabudowę kuchenną", for options
    client_phrase_acc: str | None = None  # scope sentence phrase: "zabudowę stelaża WC"
    rate_label: str | None = None  # answer to a rate question: "Malowanie sufitów"
    rate_note: str | None = None  # "cena za samo malowanie, bez gładzi"


class MaterialsConsumption(_Model):
    klej_kg_per_m2: dict[str, Pos]
    fuga_kg_per_m2: Pos
    grunt_l_per_m2: Pos
    hydroizolacja_kg_per_m2: Pos
    confirm: bool = False


class Catalog(_Model):
    version: int
    currency: str
    region: str
    profiles: dict[str, ProfileDef]
    defaults: Defaults
    discounts: Discounts
    logistics: Logistics
    travel: Travel | None = None
    materials_policy: MaterialsPolicy
    modifiers: dict[str, Modifier]
    items: tuple[Item, ...] = Field(min_length=1)
    materials_consumption: MaterialsConsumption
    terms: tuple[str, ...] = ()

    def item(self, code: str) -> Item:
        for it in self.items:
            if it.code == code:
                return it
        raise KeyError(code)

    @property
    def categories(self) -> frozenset[str]:
        return frozenset(i.category for i in self.items if i.category)
