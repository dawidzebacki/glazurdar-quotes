"""View model of the PDF offer. Pure: a priced Quote in, rows and sums out.

The hard gate lives here: `check` refuses a document whose displayed rows do not add up to
the total. Client personal data comes in through `ClientInfo` at render time only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from core.assumptions.dedupe import dedupe_assumptions, strip_option_sentences
from core.catalog.models import Catalog
from core.domain.models import JobSpec, LineKind, Quote, QuoteLine, QuoteOption, QuoteVariant
from core.render.config import (
    STAGES,
    UNIT_LABEL,
    VARIANT_REASON,
    VARIANT_REASON_DEFAULT,
    ClientInfo,
    RenderConfig,
    stage_of,
    stage_title,
)
from core.render.format import money, qty


class DocumentError(ValueError):
    """The document does not add up. Nothing is rendered."""


@dataclass(frozen=True)
class DocumentOptions:
    show_intro: bool = False  # optional letter to the client, off by default
    intro_text: str | None = None
    show_why_us: bool = False
    group_by: str = "stage"  # the only grouping implemented: "stage"
    issue_date: date | None = None
    timeline: str | None = None  # "Termin i czas realizacji", filled in by Dariusz at review


@dataclass(frozen=True)
class Row:
    nr: int
    name: str
    unit: str
    qty: str
    rate: str
    amount: str
    note: str | None = None
    conditional: bool = False


@dataclass(frozen=True)
class Group:
    name: str
    rows: tuple[Row, ...]
    subtotal: Decimal
    subtotal_text: str


@dataclass(frozen=True)
class SummaryRow:
    label: str
    amount: Decimal
    text: str
    kind: str  # group | discount | logistics | negotiated | rounding


@dataclass(frozen=True)
class VariantView:
    text: str
    saving: str
    cheaper_total: str


@dataclass(frozen=True)
class OptionView:
    name: str
    qty: str
    unit: str
    rate: str
    amount: str
    note: str | None


@dataclass
class Document:
    title: str
    location: str | None
    contractor: str
    brand: str
    date_text: str
    version: int
    intro: str | None
    why_us: tuple[str, ...]
    groups: tuple[Group, ...]
    summary: tuple[SummaryRow, ...]
    total: Decimal
    total_text: str
    variants: tuple[VariantView, ...]
    options: tuple[OptionView, ...]
    assumptions: tuple[str, ...]
    conditional_rows: tuple[Row, ...]
    terms: tuple[str, ...]
    client_name: str | None
    timeline: str | None
    warnings: list[str] = field(default_factory=list)


def _row(nr: int, ln: QuoteLine) -> Row:
    return Row(
        nr=nr,
        name=ln.name,
        unit=UNIT_LABEL[ln.unit] if ln.unit else "",
        qty=qty(ln.qty),
        rate=money(ln.unit_rate) if ln.unit_rate is not None else "",
        amount=money(ln.amount),
        note=ln.note,
        conditional=ln.conditional,
    )


def _option_view(o: QuoteOption) -> OptionView:
    amount = money(o.amount)
    if o.amount_max is not None:
        amount = f"{money(o.amount)} – {money(o.amount_max)}"
    q = qty(o.qty) if o.qty_max is None else f"{qty(o.qty)} – {qty(o.qty_max)}"
    return OptionView(o.name, q, UNIT_LABEL[o.unit], money(o.unit_rate), amount, o.note)


def _variant_view(v: QuoteVariant, catalog: Catalog) -> VariantView:
    rec, cheap = catalog.item(v.recommended), catalog.item(v.cheaper)
    reason = VARIANT_REASON.get((v.recommended, v.cheaper), VARIANT_REASON_DEFAULT)
    return VariantView(
        text=(
            f"Zalecamy {rec.client_short_name_acc or rec.name.lower()} (ujęta w sumie). "
            f"Tańsza opcja: {cheap.client_short_name or cheap.name.lower()}, {reason}. "
            f"Różnica: {money(v.saving)} zł, suma przy tańszej opcji: {money(v.cheaper_total)} zł."
        ),
        saving=money(v.saving),
        cheaper_total=money(v.cheaper_total),
    )


def build_document(
    quote: Quote,
    spec: JobSpec,
    catalog: Catalog,
    cfg: RenderConfig | None = None,
    client: ClientInfo | None = None,
    options: DocumentOptions | None = None,
) -> Document:
    cfg = cfg or RenderConfig()
    client = client or ClientInfo()
    opt = options or DocumentOptions()
    if opt.group_by != "stage":
        raise DocumentError(f"unknown grouping {opt.group_by!r}")

    items = [ln for ln in quote.lines if ln.kind is LineKind.ITEM]
    # A line with quantity 0 costs nothing and says nothing to the client: leave it out.
    shown = [ln for ln in items if ln.included and ln.qty > 0]
    by_stage: dict[str, list[QuoteLine]] = {}
    for ln in shown:
        by_stage.setdefault(stage_of(ln.code, ln.section), []).append(ln)

    groups: list[Group] = []
    nr = 0
    for stage in STAGES:
        lines = by_stage.get(stage)
        if not lines:
            continue
        rows = []
        for ln in lines:
            nr += 1
            rows.append(_row(nr, ln))
        sub = sum((ln.amount for ln in lines), Decimal(0))
        title = stage_title(stage, {ln.code for ln in lines})
        groups.append(Group(title, tuple(rows), sub, money(sub)))

    summary = [SummaryRow(g.name, g.subtotal, g.subtotal_text, "group") for g in groups]
    kinds = {
        LineKind.DISCOUNT: "discount",
        LineKind.LOGISTICS: "logistics",
        LineKind.ROUNDING: "rounding",
    }
    for ln in quote.lines:
        if ln.kind is LineKind.ITEM or not ln.included:
            continue
        kind = "negotiated" if ln.code == "rabat_negocjowany" else kinds[ln.kind]
        summary.append(SummaryRow(ln.name, ln.amount, money(ln.amount), kind))

    conditional = tuple(_row(i, ln) for i, ln in enumerate((x for x in items if x.conditional), 1))
    warnings: list[str] = []

    terms = list(quote.terms)
    if not any("obmiar" in t.lower() for t in terms):
        terms.append(cfg.measure_note)

    place = ", ".join(x for x in (client.city, client.district) if x) or None
    doc = Document(
        title="Oferta i kosztorys prac remontowo-wykończeniowych",
        location=place,
        contractor=cfg.contractor_name,
        brand=cfg.brand,
        date_text=(opt.issue_date or date.today()).strftime("%d.%m.%Y"),
        version=quote.version,
        intro=opt.intro_text if opt.show_intro and opt.intro_text else None,
        why_us=cfg.why_us if opt.show_why_us else (),
        groups=tuple(groups),
        summary=tuple(summary),
        total=quote.total,
        total_text=money(quote.total),
        variants=tuple(_variant_view(v, catalog) for v in quote.variants),
        options=tuple(_option_view(o) for o in quote.optional_lines),
        assumptions=tuple(
            a.text
            for a in strip_option_sentences(
                dedupe_assumptions(quote.assumptions),
                frozenset(o.code for o in quote.optional_lines),
            )
        ),
        conditional_rows=conditional,
        terms=tuple(terms),
        client_name=" ".join(x for x in (client.first_name, client.last_name) if x) or None,
        timeline=(opt.timeline or "").strip() or None,
        warnings=warnings,
    )
    check(doc)
    return doc


def check(doc: Document) -> None:
    """Hard gate: group rows add up to their subtotals, the summary adds up to the total."""
    for g in doc.groups:
        rows = sum(
            (Decimal(r.amount.replace("\u00a0", "").replace(",", ".")) for r in g.rows), Decimal(0)
        )
        if rows != g.subtotal:
            raise DocumentError(f"group {g.name!r}: rows {rows} != subtotal {g.subtotal}")
    summed = sum((s.amount for s in doc.summary), Decimal(0))
    if summed != doc.total:
        raise DocumentError(f"summary adds up to {summed}, total is {doc.total}")
