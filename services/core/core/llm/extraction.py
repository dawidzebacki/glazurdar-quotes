"""LLM text -> JobSpec. The model extracts structure only. Numbers must come from the text."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from decimal import Decimal
from importlib import resources

from pydantic import BaseModel, Field

from core.assumptions.signals import Signal
from core.catalog.models import Catalog
from core.domain.models import JobSpec, Room, ScopeItem
from core.geometry.derive import derive_from_text
from core.llm.provider import LLMProvider
from core.privacy import assert_redacted
from core.quantity import BASES

PROMPT_NAME = "extract.v2"


class ExtRoom(BaseModel):
    name: str
    wet: bool = False
    length_m: float | None = None
    width_m: float | None = None
    height_m: float | None = None
    floor_area_m2: float | None = None
    tiled_walls_m: list[float] = Field(default_factory=list)  # lengths the client marked for tiles


class ExtItem(BaseModel):
    code: str
    room: str | None = None
    qty: float | None = None  # only if the client gave it literally
    basis: str | None = None
    flags: list[str] = Field(default_factory=list)
    conditional: bool = False
    note: str | None = None


class ExtRateQuery(BaseModel):
    code: str
    note: str | None = None
    # What the question is about, in the client's words: "w pozostałej części mieszkania".
    context: str | None = None


class ExtractionResult(BaseModel):
    rooms: list[ExtRoom] = Field(default_factory=list)
    scope: list[ExtItem] = Field(default_factory=list)
    signals: list[str] = Field(default_factory=list)
    rate_queries: list[ExtRateQuery] = Field(default_factory=list)
    unmapped: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)


class ExtractionError(ValueError):
    """The model output is not a valid JobSpec. `issues` lists every problem found."""

    def __init__(self, issues: list[str]) -> None:
        super().__init__("; ".join(issues))
        self.issues = issues


def load_prompt(name: str = PROMPT_NAME) -> str:
    return resources.files("core.llm.prompts").joinpath(f"{name}.md").read_text(encoding="utf-8")


def build_system_prompt(catalog: Catalog, name: str = PROMPT_NAME) -> str:
    cat = "\n".join(f"- {i.code} [{i.unit.value}] {i.name}" for i in catalog.items)
    sig = "\n".join(f"- {s.value}" for s in Signal)
    mods = "\n".join(f"- {k}: {m.when}" for k, m in catalog.modifiers.items())
    return (
        load_prompt(name)
        .replace("{{CATALOG}}", cat)
        .replace("{{SIGNALS}}", sig)
        .replace("{{MODIFIERS}}", mods)
    )


# --- number guard for extraction -------------------------------------------------------------

_NUM = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)")


_WORDS = {
    "jeden": 1, "jedna": 1, "jedno": 1, "dwa": 2, "dwie": 2, "dwóch": 2, "dwoje": 2, "trzy": 3,
    "trzech": 3, "cztery": 4, "czterech": 4, "pięć": 5, "pięciu": 5, "sześć": 6, "sześciu": 6,
    "siedem": 7, "osiem": 8, "dziewięć": 9, "dziesięć": 10, "dwanaście": 12, "dwadzieścia": 20,
}  # fmt: skip
_WORD = re.compile(r"\b(" + "|".join(_WORDS) + r")\b", re.IGNORECASE)


def _text_numbers(text: str) -> set[Decimal]:
    nums = {Decimal(m.group(1).replace(",", ".")) for m in _NUM.finditer(text)}
    nums |= {Decimal(_WORDS[m.group(1).lower()]) for m in _WORD.finditer(text)}
    return nums


def _numbers_of(res: ExtractionResult) -> list[tuple[str, float]]:
    out: list[tuple[str, float]] = []
    for r in res.rooms:
        for f in ("length_m", "width_m", "height_m", "floor_area_m2"):
            v = getattr(r, f)
            if v is not None:
                out.append((f"{r.name}.{f}", v))
        out += [(f"{r.name}.tiled_walls_m", v) for v in r.tiled_walls_m]
    out += [(f"{i.code}.qty", i.qty) for i in res.scope if i.qty is not None]
    return out


UNIT_COUNT = frozenset({"szt", "kpl", "pkt"})
GUARD_CATEGORIES = ("computed", "invented", "counted")
_CAT = re.compile(r"\[(computed|invented|counted)\]$")


def classify_violation(text: str, label: str, value: float) -> str:
    """Why a number failed the guard.

    computed: equals a product, sum or perimeter of numbers in the text (the model did arithmetic).
    counted:  a small whole quantity the model counted itself (qty only), not stated in the text.
    invented: anything else.
    """
    v = Decimal(str(value))
    base = [Decimal(m.group(1).replace(",", ".")) for m in _NUM.finditer(text)]
    pool = {n * s for n in base for s in (Decimal(1), Decimal("0.01"))}
    tol = max(Decimal("0.011"), v * Decimal("0.01"))
    for a in pool:
        for b in pool:
            if any(abs(c - v) <= tol for c in (a * b, a + b, 2 * (a + b))):
                return "computed"
    if label.endswith(".qty") and v == v.to_integral_value() and 0 < v <= 20:
        return "counted"
    return "invented"


def check_numbers_grounded(
    text: str,
    res: ExtractionResult,
    catalog: Catalog | None = None,
) -> list[str]:
    """Every number the model returned must appear in the inquiry, in m or in cm.

    Returns violations. The model must not compute (no sums, no areas, no perimeters).

    Validator v2 (`catalog` given): `qty == 1` passes for count items (szt, kpl, pkt). A single
    fitting named in the text ("stelaż WC", "kabina") has no number to quote. The check only sees
    the unit and the value 1. It cannot tell if the text really names the item.
    """
    seen = _text_numbers(text)
    units = {i.code: i.unit.value for i in catalog.items} if catalog else {}
    bad: list[str] = []
    for label, v in _numbers_of(res):
        d = Decimal(str(v))
        if (
            catalog
            and label.endswith(".qty")
            and d == 1
            and units.get(label[: -len(".qty")]) in UNIT_COUNT
        ):
            continue
        if not (d in seen or d * 100 in seen or d * 10 in seen):
            bad.append(
                f"{label}={v} not found in the inquiry [{classify_violation(text, label, v)}]"
            )
    return bad


def _numbers_with_setters(
    res: ExtractionResult,
) -> list[tuple[str, float, Callable[[float], None]]]:
    """Every number in the result with a way to overwrite it."""
    out: list[tuple[str, float, Callable[[float], None]]] = []

    def room_setter(r: ExtRoom, f: str) -> Callable[[float], None]:
        return lambda x: setattr(r, f, x)

    def wall_setter(r: ExtRoom, k: int) -> Callable[[float], None]:
        return lambda x: r.tiled_walls_m.__setitem__(k, x)

    def qty_setter(it: ExtItem) -> Callable[[float], None]:
        return lambda x: setattr(it, "qty", x)

    for r in res.rooms:
        for f in ("length_m", "width_m", "height_m", "floor_area_m2"):
            v = getattr(r, f)
            if v is not None:
                out.append((f"{r.name}.{f}", v, room_setter(r, f)))
        for k, v in enumerate(r.tiled_walls_m):
            out.append((f"{r.name}.tiled_walls_m", v, wall_setter(r, k)))
    for it in res.scope:
        if it.qty is not None:
            out.append((f"{it.code}.qty", it.qty, qty_setter(it)))
    return out


def reconcile_numbers(
    text: str, res: ExtractionResult, catalog: Catalog
) -> tuple[ExtractionResult, list[str], list[str]]:
    """Guard v2. A number the model derived from numbers in the text becomes `derived`.

    core/geometry recomputes it from the text numbers and overwrites the model's value. The trace
    says what was replaced. Numbers that cannot be rebuilt stay violations (same messages as v1).
    Returns (result, derived trace, violations).
    """
    res = res.model_copy(deep=True)
    seen = _text_numbers(text)
    units = {i.code: i.unit.value for i in catalog.items}
    text_nums = sorted(seen)
    derived: list[str] = []
    bad: list[str] = []
    for label, v, setter in _numbers_with_setters(res):
        d = Decimal(str(v))
        if d in seen or d * 100 in seen or d * 10 in seen:
            continue
        code = label[: -len(".qty")] if label.endswith(".qty") else None
        if code is not None and code not in units:
            continue  # invented code: the item goes to unmapped_items, its numbers are dropped
        if code is not None and units[code] in UNIT_COUNT:
            if d == 1:
                continue  # a single fitting has no number to quote
            bad.append(f"{label}={v} not found in the inquiry [counted]")
            continue  # a count is not derivable from dimensions
        got = derive_from_text(text_nums, d, catalog.defaults)
        if got is None:
            bad.append(
                f"{label}={v} not found in the inquiry [{classify_violation(text, label, v)}]"
            )
            continue
        setter(float(got.value))
        derived.append(f"{label}: model {v} -> {got.value} by core ({got.formula})")
    return res, derived, bad


def violation_category(message: str) -> str:
    m = _CAT.search(message)
    return m.group(1) if m else "invented"


def norm(s: str) -> str:
    """Case and Polish diacritics folded: `Łazienka` == `lazienka`."""
    s = s.casefold().replace("ł", "l")
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


_TILE_FORMAT = re.compile(r"(?<!\d)(\d{2,3})\s*[x×*]\s*(\d{2,3})(?!\d)", re.IGNORECASE)
_TILE_WORD = re.compile(r"płyt|plyt|gres|kafel|kafl|format|mozaik", re.IGNORECASE)


def tile_signals_from_text(text: str) -> list[str]:
    """Signals a rule can read straight from the text: a tile format with a long side >= 100 cm.

    Only a format written next to a tile word counts ("płytki 60x120"), so a room of 250x300 does
    not trigger it. The model often misses this signal, and the price depends on it.
    """
    out: list[str] = []
    for m in _TILE_FORMAT.finditer(text):
        a, b = int(m.group(1)), int(m.group(2))
        if not (min(a, b) >= 20 and max(a, b) <= 320):
            continue
        near = text[max(0, m.start() - 40) : m.end() + 40]
        if max(a, b) >= 100 and _TILE_WORD.search(near):
            out.append(Signal.LONG_SIDE_100.value)
            break
    return out


def soften(
    res: ExtractionResult, catalog: Catalog, text: str = ""
) -> tuple[ExtractionResult, list[str]]:
    """Validator v2: invented codes, bases, flags, rooms and signals do not reject the extraction.

    Each one is moved to `unmapped` entries for review and counted as an error in the metrics.
    Room names are matched ignoring case and diacritics. Returns the cleaned result and entries.
    """
    codes = {i.code for i in catalog.items}
    sigs = {s.value for s in Signal}
    rooms_by_norm = {norm(r.name): r.name for r in res.rooms}
    out: list[str] = []
    moved: list[str] = []
    scope: list[ExtItem] = []
    for it in res.scope:
        if it.code not in codes:
            out.append(f"code:{it.code}")
            continue
        if it.qty is None and it.basis is None:
            out.append(f"qty_or_basis:{it.code}")
            continue
        if it.qty is None and it.basis not in BASES:
            out.append(f"basis:{it.code}:{it.basis}")
            continue
        flags = []
        for f in it.flags:
            if f in catalog.modifiers:
                flags.append(f)
            elif f in sigs:  # a signal written into `flags`: same meaning, wrong field
                moved.append(f)
            else:
                out.append(f"flag:{it.code}:{f}")
        room = it.room
        if room is not None:
            canon = rooms_by_norm.get(norm(room))
            if canon is None:
                out.append(f"room:{it.code}:{room}")
            room = canon
        scope.append(it.model_copy(update={"flags": flags, "room": room}))
    signals = []
    for s in [*res.signals, *moved, *tile_signals_from_text(text)]:
        if s in signals:
            continue
        if s in sigs:
            signals.append(s)
        else:
            out.append(f"signal:{s}")
    queries = []
    for q in res.rate_queries:
        if q.code in codes:
            queries.append(q)
        else:
            out.append(f"rate_query:{q.code}")
    cleaned = res.model_copy(update={"scope": scope, "signals": signals, "rate_queries": queries})
    return cleaned, out


# Entries that count as model errors in the metrics. `model:` entries are legitimate leftovers.
def invalid_entries(unmapped_items: tuple[str, ...]) -> list[str]:
    return [u for u in unmapped_items if not u.startswith("model:")]


# --- conversion ---------------------------------------------------------------------------------


def _rate_contexts(res: ExtractionResult) -> dict[str, str]:
    """Short context phrases only: no digits (the guard), no placeholders, at most 80 chars."""
    out: dict[str, str] = {}
    for q in res.rate_queries:
        c = (q.context or "").strip().rstrip(".")
        if c and len(c) <= 80 and not re.search(r"\d|\[", c):
            out.setdefault(q.code, c)
    return out


def to_jobspec(res: ExtractionResult, catalog: Catalog, inquiry_id: str) -> JobSpec:
    issues: list[str] = []
    codes = {i.code for i in catalog.items}
    sigs = {s.value for s in Signal}
    room_names = {r.name for r in res.rooms}

    for it in res.scope:
        if it.code not in codes:
            issues.append(f"unknown code {it.code!r}")
        if it.qty is None and it.basis is None:
            issues.append(f"{it.code}: needs qty or basis")
        if it.basis is not None and it.basis not in BASES:
            issues.append(f"{it.code}: unknown basis {it.basis!r}")
        for f in it.flags:
            if f not in catalog.modifiers:
                issues.append(f"{it.code}: unknown flag {f!r}")
        if it.room is not None and it.room not in room_names:
            issues.append(f"{it.code}: unknown room {it.room!r}")
    issues += [f"unknown signal {s!r}" for s in res.signals if s not in sigs]
    issues += [
        f"rate query: unknown code {q.code!r}" for q in res.rate_queries if q.code not in codes
    ]
    if issues:
        raise ExtractionError(issues)

    d = Decimal
    rooms = tuple(
        Room(
            name=r.name,
            length_m=None if r.length_m is None else d(str(r.length_m)),
            width_m=None if r.width_m is None else d(str(r.width_m)),
            height_m=None if r.height_m is None else d(str(r.height_m)),
            floor_area_m2=None if r.floor_area_m2 is None else d(str(r.floor_area_m2)),
            tiled_walls_m=tuple(d(str(x)) for x in r.tiled_walls_m),
        )
        for r in res.rooms
    )
    scope = tuple(
        ScopeItem(
            code=i.code,
            room=i.room,
            qty=None if i.qty is None else d(str(i.qty)),
            basis=None if i.qty is not None else i.basis,
            flags=tuple(i.flags),
            conditional=i.conditional,
            note=i.note,
        )
        for i in res.scope
    )
    return JobSpec(
        inquiry_id=inquiry_id,
        rooms=rooms,
        scope=scope,
        signals=tuple(dict.fromkeys(res.signals)),
        rate_queries=tuple(dict.fromkeys(q.code for q in res.rate_queries)),
        rate_contexts=_rate_contexts(res),
        open_questions=tuple(dict.fromkeys(q.strip() for q in res.open_questions if q.strip())),
    )


def drop_zero_placeholders(res: ExtractionResult) -> ExtractionResult:
    """Small models write 0 for "not given". A zero quantity or size is never real: use None."""
    rooms = [
        r.model_copy(
            update={
                f: None
                for f in ("length_m", "width_m", "height_m", "floor_area_m2")
                if getattr(r, f) is not None and getattr(r, f) <= 0
            }
            | {"tiled_walls_m": [x for x in r.tiled_walls_m if x > 0]}
        )
        for r in res.rooms
    ]
    scope = [
        i.model_copy(update={"qty": None}) if i.qty is not None and i.qty <= 0 else i
        for i in res.scope
    ]
    return res.model_copy(update={"rooms": rooms, "scope": scope})


def extract_jobspec(
    redacted_text: str,
    catalog: Catalog,
    provider: LLMProvider,
    inquiry_id: str,
    validator: str = "v2",
    prompt: str = PROMPT_NAME,
    guard: str = "v2",
) -> tuple[JobSpec, ExtractionResult]:
    """`v1`: strict, any invented code, base, flag, room or signal rejects the extraction.
    `v2` (default): room match ignores case and diacritics, qty 1 passes for count items,
    invented entries go to `JobSpec.unmapped_items`. The number guard rejects in both."""
    if validator not in ("v1", "v2"):
        raise ValueError(f"unknown validator {validator!r}")
    assert_redacted(redacted_text)
    res = drop_zero_placeholders(
        provider.structured(build_system_prompt(catalog, prompt), redacted_text, ExtractionResult)
    )
    if guard not in ("v1", "v2"):
        raise ValueError(f"unknown guard {guard!r}")
    derived: list[str] = []
    if guard == "v2":  # numbers rebuilt from the text are recomputed by core, not rejected
        res, derived, violations = reconcile_numbers(redacted_text, res, catalog)
    else:
        violations = check_numbers_grounded(
            redacted_text, res, catalog if validator == "v2" else None
        )
    if violations:
        raise ExtractionError(["number guard: " + v for v in violations])
    if validator == "v1":
        spec = to_jobspec(res, catalog, inquiry_id)
        return spec.model_copy(update={"derived": tuple(derived)}), res
    cleaned, invalid = soften(res, catalog, redacted_text)
    spec = to_jobspec(cleaned, catalog, inquiry_id)
    model_left = tuple(f"model:{u}" for u in res.unmapped)
    return (
        spec.model_copy(
            update={"unmapped_items": tuple(invalid) + model_left, "derived": tuple(derived)}
        ),
        cleaned,
    )
