"""The scope sentence of the Fixly message, built from the quote lines. No LLM.

Each catalog item has a `client_phrase_acc` (accusative phrase). A few combinations are written
as one phrase (shower, tiles, lighting, painting). Order follows the work, small items are left
out. A model may only smooth the finished sentence (see `fixly.smooth_scope`).
"""

from __future__ import annotations

from core.catalog.models import Catalog
from core.domain.models import JobSpec, Quote, QuoteLine

MINOR = frozenset(
    {"szlif_45", "otwor_w_plytce", "silikonowanie", "zabezpieczenie_schodow", "drzwiczki_rewizyjne"}
)
_ORDER: tuple[tuple[str, ...], ...] = (
    ("skuwanie_plytek", "demontaz_wanny", "wywoz_gruzu", "przygotowanie_scian"),
    ("wyrownanie_scian", "gruntowanie"),
    ("hydroizolacja",),
    ("plytki_podloga", "plytki_sciana", "pas_nad_blatem", "balkon_komplet"),
    ("stelaz_wc", "zabudowa_plyty"),
    ("montaz_kabiny", "odplyw_liniowy", "spadki_prysznic", "montaz_wanny_wolnostojacej"),
    ("montaz_brodzika", "polka_w_scianie"),
    ("bialy_montaz_lazienka", "bateria_podtynkowa", "punkt_wodkan", "przeniesienie_pralki"),
    ("lampa", "led_profil", "punkt_el_przerobka", "punkt_el_nowy", "osprzet_bialy_montaz"),
    ("szyna_karniszowa", "grzejnik_elektryczny"),
    ("wylewka", "posadzka_szpachla", "winyl_klejony", "panele_klik", "jodelka_laminat"),
    ("jodelka_winyl", "listwy_mdf", "listwy_pcv"),
    ("gladz", "malowanie_2x", "gzymsy_montaz", "gzymsy_malowanie", "tapeta_zywica"),
    ("drzwi_montaz", "kuchnia_meble"),
)
RANK = {c: i for i, grp in enumerate(_ORDER) for c in grp}
_WALLS = {1: "jednej ścianie", 2: "dwóch ścianach", 3: "trzech ścianach", 4: "czterech ścianach"}


def _tiled_walls(spec: JobSpec) -> int | None:
    counts = [len(r.tiled_walls_m) for r in spec.rooms if r.tiled_walls_m]
    return counts[0] if len(counts) == 1 and counts[0] in _WALLS else None


def _tiles(
    by: dict[str, QuoteLine], spec: JobSpec, with_counter: bool = False
) -> tuple[str, set[str]]:
    floor, wall = by.get("plytki_podloga"), by.get("plytki_sciana")
    lines = [ln for ln in (floor, wall) if ln]
    mods = {m for ln in lines for m in ln.modifiers}
    fmt = next((ln.tile_format for ln in lines if ln.tile_format), None)
    what = "mozaiki" if "mosaic" in mods else "płytek"
    if "large_format" in mods and "mosaic" not in mods:
        what += " wielkoformatowych"
    if fmt:
        what += f" {fmt}cm"
    n = _tiled_walls(spec)
    if floor and wall:
        where = f"na podłodze i {_WALLS[n]}" if n else "na podłodze i ścianach"
    else:
        where = "na podłodze" if floor else "na ścianach"
    text = f"układanie {what} {where}"
    if with_counter:
        text += " oraz nad blatem kuchennym"
    if "pattern_tiles" in mods:
        text += " w jodełkę lub na ukos"
    used = {"plytki_podloga", "plytki_sciana"}
    if "szlif_45" in by:
        text += " (wraz ze szlifowaniem narożników do 45 stopni)"
        used.add("szlif_45")
    return text, used


MAX_PHRASES = 8
_ELECTRIC = (
    "lampa",
    "led_profil",
    "punkt_el_przerobka",
    "punkt_el_nowy",
    "osprzet_bialy_montaz",
    "szyna_karniszowa",
    "grzejnik_elektryczny",
)
_FLOORS = (
    "wylewka",
    "posadzka_szpachla",
    "winyl_klejony",
    "panele_klik",
    "jodelka_laminat",
    "jodelka_winyl",
    "listwy_mdf",
    "listwy_pcv",
)
_PLUMBING = (
    "bialy_montaz_lazienka",
    "punkt_wodkan",
    "bateria_podtynkowa",
    "przeniesienie_pralki",
)
_FLOOR_NAME = {
    "winyl_klejony": "podłogę winylową",
    "panele_klik": "podłogę z paneli",
    "jodelka_laminat": "podłogę z paneli w jodełkę",
    "jodelka_winyl": "podłogę winylową w jodełkę",
}


def _electric(codes: set[str]) -> str:
    if codes <= {"lampa", "led_profil", "punkt_el_przerobka"} and "punkt_el_przerobka" in codes:
        return "montaż oświetlenia i przeróbki elektryczne" + (
            " (w tym profil LED)" if "led_profil" in codes else ""
        )
    parts = []
    if codes & {"lampa", "led_profil", "szyna_karniszowa"}:
        parts.append("oświetlenie")
    if "osprzet_bialy_montaz" in codes:
        parts.append("osprzęt")
    if "punkt_el_nowy" in codes:
        parts.append("nowe punkty")
    if "punkt_el_przerobka" in codes:
        parts.append("przeróbki punktów")
    if "grzejnik_elektryczny" in codes:
        parts.append("grzejnik")
    return f"prace elektryczne ({', '.join(parts)})"


def _floors(codes: set[str]) -> str:
    prep = (
        "wylewkę"
        if "wylewka" in codes
        else ("szlif i szpachlowanie posadzki" if "posadzka_szpachla" in codes else None)
    )
    floor = next((_FLOOR_NAME[c] for c in _FLOOR_NAME if c in codes), None)
    text = " i ".join(x for x in (prep, floor) if x)
    if codes & {"listwy_mdf", "listwy_pcv"}:
        text += " z listwami" if text else "listwy przypodłogowe"
    return text


def _plumbing(codes: set[str], with_frame: bool) -> str:
    extras = []
    if with_frame:
        extras.append("zabudową stelaża WC")
    if "punkt_wodkan" in codes:
        extras.append("przeróbką punktu wod-kan")
    if "bateria_podtynkowa" in codes:
        extras.append("osadzeniem baterii podtynkowej")
    if "przeniesienie_pralki" in codes:
        extras.append("przeniesieniem podłączenia pralki")
    tail = " i ".join(extras)
    return f"biały montaż łazienki z {tail}" if "bialy_montaz_lazienka" in codes else tail


def scope_phrases(quote: Quote, spec: JobSpec, catalog: Catalog) -> list[str]:
    """At most MAX_PHRASES phrases: related work is merged step by step when there are more."""
    out: list[str] = []
    for level in range(4):
        out = _build(quote, spec, catalog, level)
        if len(out) <= MAX_PHRASES:
            break
    return out


def _build(quote: Quote, spec: JobSpec, catalog: Catalog, level: int) -> list[str]:
    items = [ln for ln in quote.lines if ln.included and ln.kind.value == "item"]
    by = {ln.code: ln for ln in items if not ln.code.startswith("wlasna_")}
    ranked: list[tuple[int, str]] = []
    used: set[str] = set()

    def add(anchor: str, text: str, consumed: set[str]) -> None:
        ranked.append((RANK.get(anchor, 999), text))
        used.update(consumed)

    if level >= 1:
        e = {c for c in _ELECTRIC if c in by}
        if len(e) >= 2:
            add("lampa" if "lampa" in e else min(e, key=lambda c: RANK[c]), _electric(e), e)
        f = {c for c in _FLOORS if c in by}
        if len(f) >= 2:
            add(min(f, key=lambda c: RANK[c]), _floors(f), f)
        h = {c for c in _PLUMBING if c in by}
        frame = level >= 2 and "stelaz_wc" in by
        if len(h) >= 2 or (h and frame):
            used_h = h | ({"stelaz_wc", "zabudowa_plyty"} & set(by) if frame else set())
            add(min(h, key=lambda c: RANK[c]), _plumbing(h, frame), used_h)
    counter = level >= 2 and "pas_nad_blatem" in by
    if "plytki_podloga" in by or "plytki_sciana" in by:
        text, consumed = _tiles(by, spec, counter)
        if counter:
            consumed = consumed | {"pas_nad_blatem"}
        anchor = "plytki_podloga" if "plytki_podloga" in by else "plytki_sciana"
        add(anchor, text, consumed)
    if "montaz_kabiny" in by:
        walk_in = "spadki_prysznic" in by
        text = "montaż prysznica walk-in" if walk_in else "montaż kabiny prysznicowej"
        consumed = {"montaz_kabiny", "spadki_prysznic"}
        if "odplyw_liniowy" in by:
            text += " z odpływem liniowym"
            consumed.add("odplyw_liniowy")
        add("montaz_kabiny", text, consumed)
    if "gladz" in by and "malowanie_2x" in by:
        add("gladz", "gładź i malowanie ścian", {"gladz", "malowanie_2x"})
    if "lampa" in by and "led_profil" in by and "lampa" not in used:
        add("lampa", "montaż oświetlenia (w tym profilu LED)", {"lampa", "led_profil"})
    if "stelaz_wc" in by and "zabudowa_plyty" in by and "stelaz_wc" not in used:
        add("stelaz_wc", "zabudowę stelaża WC", {"stelaz_wc", "zabudowa_plyty"})
    if "skuwanie_plytek" in by and "wywoz_gruzu" in by:
        add("skuwanie_plytek", "skucie płytek z wywozem gruzu", {"skuwanie_plytek", "wywoz_gruzu"})

    for code in by:
        if code in used or code in MINOR:
            continue
        item = catalog.item(code)
        ranked.append((RANK.get(code, 999), item.client_phrase_acc or item.name.lower()))
    for ln in items:
        if ln.code.startswith("wlasna_") and "silikon" not in ln.name.lower():
            ranked.append((998, ln.name[:1].lower() + ln.name[1:]))

    out: list[str] = []
    for _, text in sorted(ranked, key=lambda x: x[0]):
        if text not in out:
            out.append(text)
    if level >= 3 and "przygotowanie podłoża" in out and "pełną hydroizolację" in out:
        i = out.index("przygotowanie podłoża")
        out.remove("pełną hydroizolację")
        out[i] = "przygotowanie podłoża i pełną hydroizolację"
    return out


def join_phrases(phrases: list[str]) -> str:
    if not phrases:
        return "prace remontowo-wykończeniowe"
    if len(phrases) == 1:
        return phrases[0]
    return ", ".join(phrases[:-1]) + " oraz " + phrases[-1]


def scope_sentence(quote: Quote, spec: JobSpec, catalog: Catalog) -> str:
    return join_phrases(scope_phrases(quote, spec, catalog))
