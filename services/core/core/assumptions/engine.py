"""Assumption rules (the plan section 5). Pure Python, no LLM.

`apply_rules` returns a new JobSpec with extra assumptions and extra scope items.
Items the spec already has (same code, room and basis) are not added twice.
Texts for the client are Polish. `reason` is internal.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from core.assumptions.dedupe import EXCLUDES, dedupe_assumptions
from core.assumptions.signals import Signal
from core.assumptions.voice import to_sg
from core.domain.models import Assumption, Confidence, JobSpec, ScopeItem, Variant

TILE_CODES = frozenset({"plytki_podloga", "plytki_sciana"})


@dataclass
class _Ctx:
    sig: frozenset[str]
    assumptions: list[Assumption] = field(default_factory=list)
    items: list[ScopeItem] = field(default_factory=list)

    def has(self, s: Signal) -> bool:
        return s.value in self.sig

    def add(self, code: str, text: str, reason: str, conf: Confidence) -> None:
        self.assumptions.append(
            Assumption(
                code=code,
                text=text,
                text_fixly=to_sg(text),
                reason=reason,
                confidence=conf,
            )
        )

    def item(self, code: str, basis: str, note: str | None = None) -> None:
        self.items.append(ScopeItem(code=code, basis=basis, note=note))


def apply_rules(spec: JobSpec) -> JobSpec:
    c = _Ctx(sig=frozenset(spec.signals))
    has = c.has

    if has(Signal.OLD_BUILDING):
        c.add(
            "old_building_demolition",
            "Zakładamy skucie starych płytek, wywóz gruzu i wyrównanie ścian.",
            "stara kamienica lub blok sprzed 1990 r.",
            Confidence.MEDIUM,
        )
        c.item("skuwanie_plytek", "floor_m2")
        c.item("skuwanie_plytek", "wet_walls_m2")
        c.item("wywoz_gruzu", "each")
        c.item("przygotowanie_scian", "walls_m2")

    developer = has(Signal.DEVELOPER_STATE) and not has(Signal.OLD_BUILDING)
    if developer:
        c.add(
            "developer_state",
            "Stan deweloperski: bez skuwania, gruntujemy i kładziemy płytki bezpośrednio.",
            "stan deweloperski lub nowe budownictwo",
            Confidence.HIGH,
        )
        c.item("gruntowanie", "floor_m2")
        c.item("gruntowanie", "walls_m2")
        c.add(
            "developer_plaster",
            "Zakładamy gładź i szlif na ścianach bez płytek, bo tynk deweloperski "
            "zwykle wymaga poprawy.",
            "tynk deweloperski zwykle wymaga poprawek",
            Confidence.MEDIUM,
        )
        c.item("gladz", "dry_walls_m2")

    # Rules that exclude other rules (see EXCLUDES): developer state replaces the pipe guess.
    fired = {"developer_state"} if developer else set()
    blocked = {b for f in fired for b in EXCLUDES.get(f, ())}

    devices = sum(
        has(d)
        for d in (
            Signal.DEVICE_WC,
            Signal.DEVICE_SINK,
            Signal.DEVICE_SHOWER_OR_TUB,
            Signal.DEVICE_WASHER,
        )
    )
    points: int | None = None
    why = ""
    if has(Signal.OLD_BUILDING) and has(Signal.FULL_RENOVATION):
        c.add(
            "pipes_replace_full_reno",
            "Zakładamy wymianę rur w łazience (nowe podejścia wod-kan).",
            "generalny remont w starym budynku: rury się wymienia",
            Confidence.MEDIUM,
        )
        points, why = max(1, devices), "wymiana rur: jeden punkt na urządzenie mokre"
    elif has(Signal.PIPES_HIDDEN):
        c.add(
            "pipes_hidden",
            "Rury są już ukryte, więc nie kujemy bruzd.",
            "klient pisze, że rury są ukryte",
            Confidence.HIGH,
        )
    elif has(Signal.PIPES_UNKNOWN) and "pipes_chasing" not in blocked:
        c.add(
            "pipes_chasing",
            "Brak informacji o rurach: zakładamy kucie bruzd, ukrycie rur i zaprawki.",
            "brak informacji o rurach",
            Confidence.LOW,
        )
        points, why = max(1, devices), "jeden punkt na urządzenie mokre"
    if developer:  # new build: one correction of a plumbing point, whatever the pipes say
        c.add(
            "developer_plumbing",
            "Zakładamy korektę jednego punktu wod-kan pod docelowy układ.",
            "stan deweloperski: jedna korekta wod-kan",
            Confidence.MEDIUM,
        )
        if points is None or not has(Signal.OLD_BUILDING):
            points, why = 1, "stan deweloperski: jedna korekta"
    if points is not None:
        c.items.append(
            ScopeItem(code="punkt_wodkan", qty=Decimal(points), note=f"{why}, do potwierdzenia")
        )

    wet_zone = has(Signal.WALK_IN_SHOWER) or has(Signal.LINEAR_DRAIN)
    if wet_zone:
        c.add(
            "wet_zone_falls",
            "Prysznic bez brodzika: spadki, hydroizolacja strefy mokrej i montaż odpływu.",
            "prysznic walk-in lub odpływ liniowy",
            Confidence.HIGH,
        )
        c.item("spadki_prysznic", "each")
    if has(Signal.LINEAR_DRAIN):
        c.item("odplyw_liniowy", "each")

    if has(Signal.WATERPROOFING_UNSPECIFIED) or wet_zone:
        c.add(
            "waterproofing_floor_wet_zone",
            "Hydroizolacja obejmuje całą podłogę i strefę mokrą.",
            "brak informacji o hydroizolacji" if not wet_zone else "jest strefa mokra",
            Confidence.HIGH,
        )
        c.item("hydroizolacja", "floor_m2")
        c.item("hydroizolacja", "wet_walls_m2")

    if has(Signal.FLOOR_AREA_ONLY):
        c.add(
            "walls_estimated",
            "Podano tylko metraż podłogi. Powierzchnię ścian szacujemy "
            "z obwodu pomnożonego przez wysokość 2,7 m, z odjęciem drzwi.",
            "podano tylko metraż podłogi",
            Confidence.MEDIUM,
        )

    if has(Signal.TILES_TO_CEILING_UNSPECIFIED):
        c.add(
            "full_tiling_default",
            "Zakładamy płytki na wszystkich ścianach łazienki do sufitu. "
            "Jeśli część ścian ma być malowana, prosimy o informację.",
            "brak informacji o wysokości płytek: domyślnie cała łazienka",
            Confidence.MEDIUM,
        )

    if has(Signal.DEVICE_WC) and not has(Signal.WC_FLOOR_STANDING):
        c.add(
            "wc_frame_default",
            "Zakładamy WC podwieszane na stelażu z zabudową płytami.",
            "standard w łazienkach: WC podwieszane",
            Confidence.MEDIUM,
        )
        c.item("stelaz_wc", "each")
        c.item("zabudowa_plyty", "each")

    if has(Signal.AREA_WITHOUT_UNIT):
        areas = [r.floor_area_m2 for r in spec.rooms if r.floor_area_m2 is not None]
        n = f" {_pl(areas[0])}" if len(areas) == 1 else ""
        c.add(
            "area_interpretation",
            f"Zapis metrażu bez jednostki przyjęto jako{n} m2 powierzchni podłogi.",
            "metraż bez jednostki przy łazience: m2 podłogi",
            Confidence.MEDIUM,
        )

    if has(Signal.WOODEN_STAIRS):
        c.add(
            "stairs_protection",
            "Dojście drewnianymi schodami: zabezpieczamy schody i ciągi.",
            "wyższa kondygnacja, dojście drewnianymi schodami",
            Confidence.HIGH,
        )
        c.item("zabezpieczenie_schodow", "each")

    extra_flags = _modifier_flags(c)
    # Rule items cover the whole job. With one room they are tied to it. With several rooms
    # they would sum every room, so the extractor must name the wet room (Phase 2).
    room = spec.rooms[0].name if len(spec.rooms) == 1 else None
    rule_items = tuple(i.model_copy(update={"room": room}) for i in c.items)
    base = _flag_items(spec.scope, extra_flags)
    if has(Signal.TILES_TO_CEILING_UNSPECIFIED):
        base = _tile_all_walls(base)
    new_items = _dedupe(base, _flag_items(rule_items, extra_flags))
    codes = {i.code for i in base}
    if (
        has(Signal.TILES_TO_CEILING_UNSPECIFIED)
        and "plytki_sciana" not in codes
        and "plytki_podloga" in codes
    ):
        new_items += (ScopeItem(code="plytki_sciana", basis="walls_m2", room=room),)
    vinyl_items, variants = _vinyl_rules(c, base + new_items)
    new_items += vinyl_items
    known = {a.code for a in spec.assumptions}
    new_assumptions = tuple(a for a in c.assumptions if a.code not in known)
    rule_codes = frozenset(a.code for a in c.assumptions)
    merged_assumptions = dedupe_assumptions(spec.assumptions + new_assumptions, rule_codes)
    questions = spec.open_questions
    if _needs_dimensions(spec, base + new_items) and _NO_DIMENSIONS not in questions:
        questions = (*questions, _NO_DIMENSIONS)
    return spec.model_copy(
        update={
            "scope": base + new_items,
            "open_questions": questions,
            "assumptions": merged_assumptions,
            "variants": spec.variants + tuple(v for v in variants if v not in spec.variants),
        }
    )


_NO_DIMENSIONS = (
    "Brak wymiarów pomieszczenia w zapytaniu: pozycje liczone z metrażu (gruntowanie, gładź i "
    "podobne) mają ilość 0. Uzupełnij wymiary albo wpisz ilości ręcznie."
)


def _needs_dimensions(spec: JobSpec, items: tuple[ScopeItem, ...]) -> bool:
    """True when an item is sized from room geometry but no room has any dimension."""
    if any(r.floor_area_m2 or r.length_m or r.width_m or r.tiled_walls_m for r in spec.rooms):
        return False
    return any(i.qty is None and i.basis not in (None, "each") for i in items)


def _pl(x: Decimal) -> str:
    return f"{x.normalize():f}".replace(".", ",")


def _tile_all_walls(items: tuple[ScopeItem, ...]) -> tuple[ScopeItem, ...]:
    """Tiles to the ceiling is the default: wall tiles counted on wet walls only widen to all."""
    return tuple(
        i.model_copy(update={"basis": "walls_m2"})
        if i.code == "plytki_sciana" and i.qty is None and i.basis == "wet_walls_m2"
        else i
        for i in items
    )


def _vinyl_rules(
    c: _Ctx, items: tuple[ScopeItem, ...]
) -> tuple[tuple[ScopeItem, ...], list[Variant]]:
    """Glued vinyl always needs floor preparation: levelling screed recommended, patching cheaper.

    A preparation the extractor or client already listed is kept as it is.
    """
    codes = {i.code for i in items}
    vinyl = [i for i in items if i.code == "winyl_klejony"]
    if not vinyl or "posadzka_szpachla" in codes:
        return (), []
    added: tuple[ScopeItem, ...] = ()
    if "wylewka" not in codes:
        v = vinyl[0]
        added = (
            ScopeItem(
                code="wylewka",
                room=v.room,
                qty=v.qty,
                basis=v.basis or "floor_m2",
                note="przygotowanie podłoża pod winyl",
            ),
        )
    c.add(
        "vinyl_substrate",
        "Pod winyl klejony zakładamy wylewkę samopoziomującą. "
        "Tańsza opcja: szlif i szpachlowanie, do potwierdzenia na miejscu.",
        "winyl klejony zawsze wymaga przygotowania podłoża",
        Confidence.MEDIUM,
    )
    return added, [Variant(recommended="wylewka", cheaper="posadzka_szpachla")]


def _modifier_flags(c: _Ctx) -> dict[str, tuple[str, ...]]:
    """Modifier names (as in the catalog) that apply per item family, from signals."""
    tile: list[str] = []
    if c.has(Signal.LONG_SIDE_100):
        tile.append("large_format")
    if c.has(Signal.HERRINGBONE) or c.has(Signal.DIAGONAL):
        tile.append("pattern_tiles")
    if c.has(Signal.MOSAIC):
        tile.append("mosaic")
    demo: list[str] = []
    if c.has(Signal.UPPER_FLOOR_NO_LIFT):
        demo.append("no_lift_demolition")
    return {"tiles": tuple(tile), "demolition": tuple(demo)}


_FAMILY = {
    "plytki_podloga": "tiles",
    "plytki_sciana": "tiles",
    "skuwanie_plytek": "demolition",
    "wywoz_gruzu": "demolition",
}


def _flag_items(
    items: tuple[ScopeItem, ...],
    flags: dict[str, tuple[str, ...]],
) -> tuple[ScopeItem, ...]:
    out: list[ScopeItem] = []
    for it in items:
        fam = _FAMILY.get(it.code)
        add = tuple(f for f in flags.get(fam, ()) if f not in it.flags) if fam else ()
        out.append(it.model_copy(update={"flags": it.flags + add}) if add else it)
    return tuple(out)


def _dedupe(existing: tuple[ScopeItem, ...], new: tuple[ScopeItem, ...]) -> tuple[ScopeItem, ...]:
    """Items the spec already lists win: a rule never adds a code the extractor or client gave."""
    have = {i.code for i in existing}
    return tuple(it for it in new if it.code not in have)
