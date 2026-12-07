"""Render configuration and the client data that exists only at render time.

`ClientInfo` (name, city, district) is passed to the renderers by the caller, locally. It is never
stored in graph state, never sent to an LLM and never sent to Langfuse (hard rule 5).
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict

from core.domain.models import Unit

STAGES: tuple[str, ...] = (
    "Przygotowanie i demontaż",
    "Hydroizolacja, odpływy i zabudowy",
    "Płytki",
    "Hydraulika i biały montaż",
    "Elektryka",
    "Podłogi",
    "Ściany i wykończenie",
    "Pozycje dodatkowe",
    "Pozostałe",
)

_STAGE_CODES: dict[str, list[str]] = {
    STAGES[0]: [
        *("skuwanie_plytek", "wywoz_gruzu", "zabezpieczenie_schodow", "przygotowanie_scian"),
        *("gruntowanie", "wyrownanie_scian", "demontaz_wanny"),
    ],
    STAGES[1]: [
        *("hydroizolacja", "odplyw_liniowy", "spadki_prysznic", "zabudowa_plyty"),
        *("polka_w_scianie", "drzwiczki_rewizyjne"),
    ],
    STAGES[2]: [
        *("plytki_podloga", "plytki_sciana", "szlif_45", "otwor_w_plytce", "silikonowanie"),
        *("pas_nad_blatem", "balkon_komplet"),
    ],
    STAGES[3]: [
        *("stelaz_wc", "punkt_wodkan", "przeniesienie_pralki", "bateria_podtynkowa"),
        *("bialy_montaz_lazienka", "montaz_kabiny", "montaz_wanny_wolnostojacej"),
        "montaz_brodzika",
    ],
    STAGES[4]: [
        *("punkt_el_przerobka", "punkt_el_nowy", "osprzet_bialy_montaz", "lampa"),
        *("led_profil", "szyna_karniszowa", "grzejnik_elektryczny"),
    ],
    STAGES[5]: [
        *("posadzka_szpachla", "wylewka", "winyl_klejony", "panele_klik", "jodelka_laminat"),
        *("jodelka_winyl", "listwy_mdf", "listwy_pcv"),
    ],
    STAGES[6]: [
        *("gladz", "malowanie_2x", "gzymsy_montaz", "gzymsy_malowanie", "tapeta_zywica"),
        *("drzwi_montaz", "kuchnia_meble"),
    ],
}
STAGE_OF: dict[str, str] = {c: s for s, codes in _STAGE_CODES.items() for c in codes}

UNIT_LABEL: dict[Unit, str] = {
    Unit.M2: "m²",
    Unit.MB: "mb",
    Unit.SZT: "szt.",
    Unit.KPL: "kpl.",
    Unit.PKT: "pkt",
}

WHY_US: tuple[str, ...] = (
    "Brak zaliczek. Płatność etapami, po odbiorze wykonanych prac.",
    "Rabat 10% sklepu budowlanego na materiały i chemię budowlaną trafia do klienta.",
    "Materiały rozliczamy według paragonów, w pełni transparentnie.",
    "Logistykę i transport materiałów wyceniamy jako jedną, stałą pozycję.",
    "Przejrzysty kosztorys z cenami jednostkowymi.",
)


# One sentence of reasoning per (recommended, cheaper) pair. Shown next to the cheaper option.
VARIANT_REASON: dict[tuple[str, str], str] = {
    ("wylewka", "posadzka_szpachla"): "większe ryzyko odwzorowania nierówności na winylu",
}
VARIANT_REASON_DEFAULT = "mniejszy zakres prac, ostateczny wybór po ocenie na miejscu"


class RenderConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    contractor_name: str = "Dariusz GlazurDar, usługi glazurnicze i wykończeniowe"
    brand: str = "Glazur-Dar"
    signature_name: str = "Dariusz"
    why_us: tuple[str, ...] = WHY_US
    measure_note: str = "Ostateczne rozliczenie następuje według obmiaru po wykonaniu prac."
    font_family: str = '"Segoe UI", Arial, "Liberation Sans", "DejaVu Sans", sans-serif'


class ClientInfo(BaseModel):
    """Personal data of the client. Render time only, local, from the redaction map."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    first_name: str | None = None
    last_name: str | None = None
    city: str | None = None
    district: str | None = None

    def __repr__(self) -> str:  # never leak the name into logs by accident
        return "ClientInfo(<redacted>)"


# Stems that show a group is named in the scope sentence. Extra groups need no keyword.
STAGE_KEYWORDS: dict[str, tuple[str, ...]] = {
    STAGES[0]: ("przygotowan", "skuc", "demonta", "grunt", "wywóz", "wywoz"),
    STAGES[1]: ("hydroizol", "odpływ", "odplyw", "spadk", "zabudow"),
    STAGES[2]: ("płytk", "płytek", "plytk", "plytek", "mozaik", "glazur"),
    STAGES[3]: ("hydraul", "biał", "kabin", "prysznic", "stelaż", "wod-kan", "umywal", "wann"),
    STAGES[4]: ("elektr", "oświetl", "lamp", "led", "gniazd"),
    STAGES[5]: ("podłog", "podlog", "winyl", "panel", "wylew", "posadz", "jodeł", "listw"),
    STAGES[6]: ("ścian", "scian", "gładź", "gładz", "malowan", "drzwi", "tapet", "gzyms"),
}

# Short context for the variant sentence: "Pod winyl zalecam ...".
VARIANT_CONTEXT: dict[tuple[str, str], str] = {("wylewka", "posadzka_szpachla"): "pod winyl"}

DEMOLITION_CODES = frozenset({"skuwanie_plytek", "wywoz_gruzu", "demontaz_wanny"})
PREP_NO_DEMOLITION = "Przygotowanie podłoża"


def stage_of(code: str, section: str | None = None) -> str:
    if section in STAGES:
        return section
    if code.startswith("wlasna_"):
        return "Pozycje dodatkowe"
    return STAGE_OF.get(code, "Pozostałe")


def stage_title(stage: str, codes: set[str]) -> str:
    """Group title shown to the client: demolition is named only when there is demolition."""
    if stage == STAGES[0] and not codes & DEMOLITION_CODES:
        return PREP_NO_DEMOLITION
    return stage
