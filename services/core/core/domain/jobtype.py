"""Kind of job, for the opening sentence of the Fixly message. Deterministic, no LLM."""

from __future__ import annotations

from decimal import Decimal

from core.domain.models import JobSpec, JobType

_WET = ("łazien", "lazien", "wc", "toalet")
_FLOOR_ONLY = {"winyl_klejony", "panele_klik", "jodelka_laminat", "jodelka_winyl", "wylewka",
                "posadzka_szpachla", "listwy_mdf", "listwy_pcv"}  # fmt: skip
# Items that only exist in a bathroom. A small local model often returns no rooms at all, so these
# decide the type when the rooms are missing (deterministic, not a model guess).
_BATHROOM_ONLY = {
    "odplyw_liniowy",
    "montaz_kabiny",
    "montaz_brodzika",
    "spadki_prysznic",
    "stelaz_wc",
    "montaz_wanny_wolnostojacej",
    "demontaz_wanny",
    "bialy_montaz_lazienka",
    "bateria_podtynkowa",
}
PHRASE: dict[str, str] = {
    "lazienka": "remontu łazienki",
    "mieszkanie": "wykończenia mieszkania",
    "kuchnia": "remontu kuchni",
    "podlogi": "wykonania podłóg",
    "balkon": "remontu balkonu",
    "inne": "prac remontowo-wykończeniowych",
}


def infer_job_type(spec: JobSpec) -> JobType:
    if spec.job_type is not None:
        return spec.job_type
    names = [r.name.lower() for r in spec.rooms]
    area = sum((r.floor_area_m2 or Decimal(0) for r in spec.rooms), Decimal(0))
    if len(names) >= 3 or area > 20:
        return "mieszkanie"
    if len(names) == 1 or all(any(w in n for w in _WET) for n in names):
        n = names[0] if names else ""
        if any(w in n for w in _WET):
            return "lazienka"
        if "kuchn" in n:
            return "kuchnia"
        if "balkon" in n or "taras" in n:
            return "balkon"
    if not spec.rooms and any(i.code in _BATHROOM_ONLY for i in spec.scope):
        return "lazienka"
    if spec.scope and all(i.code in _FLOOR_ONLY for i in spec.scope):
        return "podlogi"
    return "inne"


LABEL: dict[str, str] = {
    "lazienka": "Łazienka",
    "mieszkanie": "Mieszkanie",
    "kuchnia": "Kuchnia",
    "podlogi": "Podłogi",
    "balkon": "Balkon",
    "inne": "Inne prace",
}


def job_label(spec: JobSpec) -> str:
    """Short nominative name of the job type, for the panel. Same inference as the message."""
    return LABEL[infer_job_type(spec)]
