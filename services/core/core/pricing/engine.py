"""Deterministic pricing. Rates x quantities x modifiers, discounts, logistics, rounding.

The total always equals the sum of included lines: rounding to the nearest 50 zł is an
explicit `rounding` line, and `Quote` validates the sum on construction.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Decimal

from core.catalog.models import Catalog
from core.catalog.trips import estimate_trips
from core.domain.models import (
    JobSpec,
    LineKind,
    Profile,
    Quote,
    QuoteLine,
    QuoteOption,
    QuoteVariant,
    Unit,
)
from core.geometry.rooms import q2
from core.quantity import ResolvedItem, resolve_quantities

LOGISTICS_CODE = "logistyka"
VOLUME_CODE = "rabat_wolumen"
NEGOTIATED_CODE = "rabat_negocjowany"
ROUNDING_CODE = "zaokraglenie"


class PricingError(ValueError):
    """Pricing input is inconsistent."""


@dataclass(frozen=True)
class CustomLine:
    """A one-off line added in review (for example moving a door opening). Manual price."""

    name: str
    qty: Decimal
    unit_rate: Decimal
    unit: Unit | None = None
    section: str | None = None  # document section, for example "Płytki"


@dataclass(frozen=True)
class LineEdit:
    """A manual change of one priced line, by catalog code. None leaves that part as computed."""

    qty: Decimal | None = None
    unit_rate: Decimal | None = None


_TILE_BASE = {"plytki_podloga": "na podłodze", "plytki_sciana": "na ścianie"}


def display_name(
    code: str, catalog_name: str, flags: tuple[str, ...], tile_format: str | None
) -> str:
    """Client-facing line name. The tile name follows the modifier, never a stale size cap."""
    where = _TILE_BASE.get(code)
    if where is None or not flags:
        return catalog_name
    fmt = f" ({tile_format})" if tile_format else ""
    if "mosaic" in flags:
        return f"Układanie mozaiki {where}"
    if "pattern_tiles" in flags:
        return f"Układanie płytek {where} w jodełkę lub na ukos"
    if "large_format" in flags:
        return f"Układanie płytek wielkoformatowych {where}{fmt}"
    return catalog_name


def effective_rate(catalog: Catalog, item: ResolvedItem, profile: Profile) -> Decimal:
    cat_item = catalog.item(item.code)
    rate = cat_item.standard
    for name in item.flags:
        mod = catalog.modifiers.get(name)
        if mod is None:
            raise PricingError(f"{item.code}: unknown modifier flag {name!r}")
        if cat_item.category in mod.applies_to:
            rate *= mod.factor
    rate *= catalog.profiles[profile.value].multiplier
    return q2(rate)


def trips_for(catalog: Catalog, labour: Decimal) -> int:
    return estimate_trips(catalog.logistics.trips_rule, labour)


def price_job(
    spec: JobSpec,
    catalog: Catalog,
    profile: Profile,
    *,
    quote_id: str,
    version: int = 1,
    include_conditional: bool = True,
    negotiated_discount_pln: Decimal | None = None,
    negotiated_note: str | None = None,
    custom_lines: Sequence[CustomLine] = (),
    line_edits: Mapping[str, LineEdit] | None = None,
    _with_variants: bool = True,
) -> Quote:
    resolved = resolve_quantities(spec, catalog)

    # One line per (code, effective rate, conditional). Same work in several rooms is merged.
    merged: dict[tuple[str, Decimal, bool], Decimal] = {}
    notes: dict[tuple[str, Decimal, bool], list[str]] = {}
    names: dict[tuple[str, Decimal, bool], str] = {}
    meta: dict[tuple[str, Decimal, bool], tuple[str | None, tuple[str, ...]]] = {}
    for r in resolved:
        rate = effective_rate(catalog, r, profile)
        key = (r.code, rate, r.conditional)
        meta.setdefault(key, (r.tile_format, r.flags))
        names.setdefault(
            key, display_name(r.code, catalog.item(r.code).name, r.flags, r.tile_format)
        )
        merged[key] = merged.get(key, Decimal(0)) + r.qty
        if r.note:
            notes.setdefault(key, []).append(r.note)

    edits = dict(line_edits or {})
    for code, e in edits.items():
        if (e.qty is not None and e.qty <= 0) or (e.unit_rate is not None and e.unit_rate < 0):
            raise PricingError(f"{code}: quantity must be above 0 and the rate not negative")
        n = sum(1 for k in merged if k[0] == code)
        if n == 0:
            raise PricingError(f"{code}: no such line to edit")
        if e.qty is not None and n > 1:
            raise PricingError(f"{code}: {n} lines share this code, edit the quantity per room")

    lines: list[QuoteLine] = []
    for key, qty in merged.items():
        code, rate, conditional = key
        item = catalog.item(code)
        qty = q2(qty)
        edit = edits.get(code)
        catalog_rate: Decimal | None = None
        price_override = qty_override = False
        if edit is not None and edit.qty is not None and q2(edit.qty) != qty:
            qty, qty_override = q2(edit.qty), True
        if edit is not None and edit.unit_rate is not None and q2(edit.unit_rate) != rate:
            catalog_rate, rate, price_override = rate, q2(edit.unit_rate), True
        internal = "; ".join(notes.get(key, [])) or None
        lines.append(
            QuoteLine(
                code=code,
                name=names[key],
                kind=LineKind.ITEM,
                unit=item.unit,
                qty=qty,
                unit_rate=rate,
                amount=q2(qty * rate),
                conditional=conditional,
                included=include_conditional or not conditional,
                internal_note=internal,
                tile_format=meta[key][0],
                modifiers=meta[key][1],
                price_override=price_override,
                qty_override=qty_override,
                catalog_rate=catalog_rate,
            )
        )

    for n, cl in enumerate(custom_lines, start=1):
        if cl.qty < 0 or cl.unit_rate < 0:
            raise PricingError("custom line quantity and rate must not be negative")
        lines.append(
            QuoteLine(
                code=f"wlasna_{n}",
                name=cl.name,
                kind=LineKind.ITEM,
                unit=cl.unit,
                qty=q2(cl.qty),
                unit_rate=q2(cl.unit_rate),
                amount=q2(cl.qty * cl.unit_rate),
                internal_note="pozycja ręczna",
                section=cl.section,
            )
        )

    labour = sum((ln.amount for ln in lines if ln.included), Decimal(0))

    trips = trips_for(catalog, labour)
    logistics = q2(Decimal(trips) * catalog.logistics.per_trip_pln)
    lines.append(
        QuoteLine(
            code=LOGISTICS_CODE,
            name="Logistyka i transport materiałów",
            kind=LineKind.LOGISTICS,
            amount=logistics,
        )
    )

    pct = Decimal(0)
    for tier in catalog.discounts.volume:
        if labour > tier.labour_above:
            pct = tier.pct
    if pct > 0:
        lines.append(
            QuoteLine(
                code=VOLUME_CODE,
                name=f"Rabat za wielkość zlecenia ({pct.normalize():f}%)",
                kind=LineKind.DISCOUNT,
                amount=-q2(labour * pct / 100),
            )
        )

    if negotiated_discount_pln:
        if negotiated_discount_pln < 0:
            raise PricingError("negotiated discount must be given as a positive amount")
        lines.append(
            QuoteLine(
                code=NEGOTIATED_CODE,
                name="Rabat",
                kind=LineKind.DISCOUNT,
                amount=-q2(negotiated_discount_pln),
                internal_note=negotiated_note,
            )
        )

    subtotal = sum((ln.amount for ln in lines if ln.included), Decimal(0))
    step = catalog.defaults.total_rounding_pln
    mode = ROUND_FLOOR if catalog.defaults.total_rounding_mode == "down" else ROUND_HALF_UP
    rounded = (subtotal / step).quantize(Decimal(1), rounding=mode) * step
    if rounded != subtotal:
        lines.append(
            QuoteLine(
                code=ROUNDING_CODE,
                name="Zaokrąglenie",
                kind=LineKind.ROUNDING,
                amount=q2(rounded - subtotal),
            )
        )

    variants: list[QuoteVariant] = []
    for v in spec.variants if _with_variants else ():
        rec = next((ln for ln in lines if ln.code == v.recommended and ln.included), None)
        if rec is None:  # the recommended line is not in this quote: nothing to compare
            continue
        cheaper_rate = effective_rate(
            catalog, ResolvedItem(v.cheaper, rec.qty, (), False, None), profile
        )
        cheaper_amount = q2(rec.qty * cheaper_rate)
        swapped = spec.model_copy(
            update={
                "scope": tuple(
                    it.model_copy(update={"code": v.cheaper}) if it.code == v.recommended else it
                    for it in spec.scope
                ),
                "variants": (),
            }
        )
        alt = price_job(
            swapped,
            catalog,
            profile,
            quote_id=quote_id,
            version=version,
            include_conditional=include_conditional,
            negotiated_discount_pln=negotiated_discount_pln,
            negotiated_note=negotiated_note,
            custom_lines=custom_lines,
            line_edits={k: e for k, e in edits.items() if k != v.recommended},
            _with_variants=False,
        )
        variants.append(
            QuoteVariant(
                recommended=v.recommended,
                cheaper=v.cheaper,
                recommended_amount=rec.amount,
                cheaper_amount=cheaper_amount,
                saving=rec.amount - cheaper_amount,
                cheaper_total=alt.total,
            )
        )

    options: list[QuoteOption] = []
    mult = catalog.profiles[profile.value].multiplier
    for o in spec.optional:
        item = catalog.item(o.code)
        rate = q2(item.standard * mult)
        options.append(
            QuoteOption(
                code=o.code,
                name=item.name,
                unit=item.unit,
                qty=o.qty,
                qty_max=o.qty_max,
                unit_rate=rate,
                amount=q2(o.qty * rate),
                amount_max=None if o.qty_max is None else q2(o.qty_max * rate),
                note=o.note,
                internal_note=o.internal_note,
            )
        )

    return Quote(
        id=quote_id,
        version=version,
        profile=profile,
        lines=tuple(lines),
        total=q2(rounded),
        assumptions=spec.assumptions,
        terms=catalog.terms,
        variants=tuple(variants),  # shown beside the total, never inside it
        optional_lines=tuple(options),  # same: outside the total
    )
