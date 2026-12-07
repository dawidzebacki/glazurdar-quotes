"""Fixly message: a short plain-text reply in Dariusz's tone, first person singular.

The scope sentence is built from the quote lines without a model. A model may only smooth it
(optional flag). Assumptions are fixed rule texts. Every number is inserted by the template and a
number guard runs on the final text. The client's name is added here, locally, after redaction:
it is never an input of any LLM call.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from decimal import Decimal

from jinja2 import Environment, PackageLoader
from pydantic import BaseModel, ConfigDict

from core.assumptions.dedupe import dedupe_assumptions, strip_option_sentences
from core.assumptions.voice import to_sg
from core.catalog.models import Catalog
from core.domain.jobtype import PHRASE, infer_job_type
from core.domain.models import Confidence, JobSpec, Quote, QuoteLine
from core.geometry import room_geometry
from core.llm.extraction import load_prompt
from core.llm.provider import LLMOutputError, LLMProvider
from core.render.config import (
    STAGE_KEYWORDS,
    STAGES,
    VARIANT_CONTEXT,
    ClientInfo,
    RenderConfig,
    stage_of,
    stage_title,
)
from core.render.format import money, number_tokens, qty
from core.render.polish import addressee, locative
from core.render.scope import scope_phrases, scope_sentence

PROMPT_NAME = "fixly.v3"
MAX_BODY_CHARS = 1200  # without the assumptions block
MIN_GROUP_SHARE = Decimal("0.10")  # a group above this share of the total must be named
_UNIT_PLAIN = {"m2": "m2", "mb": "mb", "szt": "szt.", "kpl": "kpl.", "pkt": "pkt"}
_DIGIT = re.compile(r"\d")
_INTERNAL = re.compile(r"\b(premium|standard\w*|profil\w*)\b", re.IGNORECASE)

_env = Environment(
    loader=PackageLoader("core.render", "templates"),
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=False,
)


class FixlyProse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    works_list: str


class FixlyGuardError(ValueError):
    """The final message holds a number that the template did not insert."""


@dataclass
class FixlyMessage:
    text: str
    body_chars: int  # length without the assumptions block
    warnings: list[str] = field(default_factory=list)
    used_fallback_prose: bool = True  # True: the scope sentence is the deterministic one


def _items(quote: Quote) -> list[QuoteLine]:
    return [ln for ln in quote.lines if ln.included and ln.kind.value == "item"]


def big_groups(quote: Quote) -> list[str]:
    """Stages that hold more than 10% of the item value, by their internal stage name."""
    items = _items(quote)
    total = sum((ln.amount for ln in items), Decimal(0))
    if total <= 0:
        return []
    share: dict[str, Decimal] = {}
    for ln in items:
        st = stage_of(ln.code, ln.section)
        share[st] = share.get(st, Decimal(0)) + ln.amount
    return [s for s in STAGES if s in STAGE_KEYWORDS and share.get(s, 0) / total > MIN_GROUP_SHARE]


def missing_groups(text: str, quote: Quote) -> list[str]:
    low = text.lower()
    return [s for s in big_groups(quote) if not any(k in low for k in STAGE_KEYWORDS[s])]


def _top_assumptions(quote: Quote, limit: int = 4) -> list[str]:
    """The ones most worth confirming first: low confidence before high. Display order kept."""
    rank = {Confidence.LOW: 0, Confidence.MEDIUM: 1, Confidence.HIGH: 2}
    items = strip_option_sentences(
        dedupe_assumptions(quote.assumptions), frozenset(o.code for o in quote.optional_lines)
    )
    chosen = sorted(range(len(items)), key=lambda i: (rank[items[i].confidence], i))
    return [items[i].text_fixly or to_sg(items[i].text) for i in sorted(chosen[:limit])]


def _area_text(spec: JobSpec, catalog: Catalog) -> str | None:
    total = sum((room_geometry(r, catalog.defaults).floor_m2 for r in spec.rooms), Decimal(0))
    return qty(total) if total > 0 else None


def _rate_line(code: str, quote: Quote, catalog: Catalog, context: str | None = None) -> str:
    item = catalog.item(code)
    rate = item.standard * catalog.profiles[quote.profile.value].multiplier
    note = f" ({item.rate_note})" if item.rate_note else ""
    unit = _UNIT_PLAIN[item.unit.value]
    label = item.rate_label or item.name
    if context:
        label = f"{label} {context.strip()}"
    return f"{label}: {money(rate, cents=False)} zł/{unit}{note}."


def _variant_sentences(quote: Quote, catalog: Catalog) -> list[str]:
    out = []
    for v in quote.variants:
        rec, cheap = catalog.item(v.recommended), catalog.item(v.cheaper)
        rec_acc = rec.client_short_name_acc or rec.name.lower()
        cheap_nom = cheap.client_short_name or cheap.name.lower()
        ctx = VARIANT_CONTEXT.get((v.recommended, v.cheaper))
        lead = f"{ctx[:1].upper() + ctx[1:]} zalecam" if ctx else "Zalecam"
        out.append(
            f"{lead} {rec_acc}. Tańsza opcja to {cheap_nom}, "
            f"wtedy suma wynosi {money(v.cheaper_total, cents=False)} zł."
        )
    return out


def _option_sentences(quote: Quote, catalog: Catalog) -> list[str]:
    out = []
    for o in quote.optional_lines:
        item = catalog.item(o.code)
        phrase = item.option_phrase or f"wykonać {item.client_short_name_acc or item.name.lower()}"
        amount = money(o.amount, cents=False)
        if o.amount_max is not None:
            amount = f"od {amount} do {money(o.amount_max, cents=False)}"
        out.append(f"Mogę też {phrase}: {amount} zł, poza powyższą sumą.")
    return out


def smooth_scope(
    provider: LLMProvider, phrases: list[str], sentence: str, quote: Quote
) -> str | None:
    """Optional: a model smooths the finished sentence. Anything but a pure rewording is refused.

    Refused: a phrase missing, a PDF group name that is not in the sentence, a repeated
    three-word phrase, a number the sentence did not have, or a much longer text.
    """
    payload = json.dumps({"sentence": sentence, "phrases": phrases}, ensure_ascii=False)
    try:
        prose = provider.structured(load_prompt(PROMPT_NAME), payload, FixlyProse)
    except LLMOutputError:
        return None
    text = re.sub(r"^zakres obejmuje\s+", "", prose.works_list.strip(), flags=re.IGNORECASE)
    text = text.rstrip(".")
    low, base = text.lower(), sentence.lower()
    codes = {ln.code for ln in _items(quote)}
    groups = [stage_title(s, codes).lower() for s in STAGES] + ["przygotowanie i demontaż"]
    ok = (
        bool(text)
        and len(text) <= len(sentence) * 1.25 + 20
        and all(p.lower() in low for p in phrases)
        and not any(g in low and g not in base for g in groups)
        and not _INTERNAL.search(text)
        and all(t in set(number_tokens(sentence)) for t in number_tokens(text))
        and not _repeats(text)
    )
    return text if ok else None


def _repeats(text: str) -> bool:
    """True when a three-word phrase occurs twice: a typical small-model loop."""
    w = re.findall(r"\w+", text.lower())
    grams = [tuple(w[i : i + 3]) for i in range(len(w) - 2)]
    return len(grams) != len(set(grams))


def _lower_first(t: str) -> str:
    return t[:1].lower() + t[1:]


def render_fixly(
    quote: Quote,
    spec: JobSpec,
    catalog: Catalog,
    client: ClientInfo | None = None,
    cfg: RenderConfig | None = None,
    provider: LLMProvider | None = None,
    *,
    deadline_sentence: str | None = None,
    greeting: str | None = None,
    smooth: bool = False,
) -> FixlyMessage:
    cfg = cfg or RenderConfig()
    client = client or ClientInfo()
    warnings: list[str] = []

    assumptions = _top_assumptions(quote)
    phrases = scope_phrases(quote, spec, catalog)
    det_sentence = scope_sentence(quote, spec, catalog)
    works_list, fallback = det_sentence, True
    if smooth and provider is not None:
        smoothed = smooth_scope(provider, phrases, det_sentence, quote)
        if smoothed is None:
            warnings.append("Model nie wygładził zdania o zakresie: wersja deterministyczna.")
        else:
            works_list, fallback = _lower_first(smoothed), False

    who = addressee(client.first_name)
    if client.first_name and who is None:
        warnings.append("Imię spoza tabeli: powitanie bez imienia, forma Państwa.")
    if who is None:
        line, your, your_short = "Dzień dobry,", "Państwa", "Państwu"
    elif who[0] == "f":
        line, your, your_short = f"Dzień dobry Pani {who[1]},", "Pani", "Pani"
    else:
        line, your, your_short = f"Dzień dobry Panie {who[1]},", "Pana", "Panu"
    if greeting and greeting.strip():
        line = greeting.strip()
    elif who is not None:
        warnings.append("Sprawdź odmianę imienia w powitaniu.")

    deadline = (deadline_sentence or "").strip()
    if not deadline:
        warnings.append("Brak terminu: wiadomość bez sekcji terminu (uzupełnia wykonawca).")
    city = locative(client.city)
    if city and city.startswith("w miejscowości"):
        warnings.append(f"Miejscowość spoza tabeli: {client.city}.")
    place = f"{city} ({client.district})" if city and client.district else city

    terms = [to_sg(t) for t in quote.terms if "założeniach" not in t and "obmiar" not in t.lower()]
    rate_lines = [
        _rate_line(c, quote, catalog, spec.rate_contexts.get(c)) for c in spec.rate_queries
    ]
    variants = _variant_sentences(quote, catalog)
    options = _option_sentences(quote, catalog)
    text = (
        _env.get_template("fixly.txt.j2")
        .render(
            greeting=line,
            your=your,
            your_short=your_short,
            scope_short=PHRASE[infer_job_type(spec)],
            area=_area_text(spec, catalog),
            place=place,
            works_list=works_list,
            total=money(quote.total, cents=False),
            variants=variants,
            options=options,
            assumptions=assumptions,
            terms=terms,
            rate_lines=rate_lines,
            deadline=deadline,
            signature=f"{cfg.signature_name}\n{cfg.brand}",
        )
        .strip()
    )

    _guard(
        text,
        quote,
        spec,
        catalog,
        [*assumptions, *terms, deadline, line, *rate_lines, det_sentence],
    )
    body = text
    if assumptions:
        start, end = text.index("Przyjęte założenia"), text.index("Ważne informacje organizacyjne")
        body = text[:start] + text[end:]
    if len(body) > MAX_BODY_CHARS:
        warnings.append(f"Wiadomość ma {len(body)} znaków bez założeń (cel: do {MAX_BODY_CHARS}).")
    return FixlyMessage(text, len(body), warnings, fallback)


def _guard(
    text: str, quote: Quote, spec: JobSpec, catalog: Catalog, fixed_texts: list[str]
) -> None:
    """Every number in the final text was inserted by the template or sits in a fixed text.

    Allowed: the total, the cheaper totals, option amounts, the floor area, tile formats from
    line names, rates (all formatted by us), digits inside rule texts, terms and the sentences
    Dariusz wrote (deadline, greeting). Anything else, for example a figure that slipped in
    through model prose, is refused.
    """
    allowed: set[str] = set(number_tokens(money(quote.total, cents=False)))
    for v in quote.variants:
        allowed |= set(number_tokens(money(v.cheaper_total, cents=False)))
    for o in quote.optional_lines:
        allowed |= set(number_tokens(money(o.amount, cents=False)))
        if o.amount_max is not None:
            allowed |= set(number_tokens(money(o.amount_max, cents=False)))
    area = _area_text(spec, catalog)
    if area:
        allowed |= set(number_tokens(area))
    allowed |= set(number_tokens(" ".join(ln.name for ln in _items(quote))))
    for fixed in fixed_texts:
        allowed |= set(number_tokens(fixed))
    bad = [t for t in number_tokens(text) if t not in allowed]
    if bad:
        raise FixlyGuardError(f"numbers not inserted by the template: {bad}")
