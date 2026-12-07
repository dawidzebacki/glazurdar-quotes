"""Eval harness for extraction. Metrics per the plan section 6, hard gates per the rules.

Two case formats are read.
  * synthetic (S01..S20): {case_id, source.inquiry_text, known_names, expected_scope_codes, ...}.
    Layer (a) = codes of lines with `assumed: false` (what the client said). Labels are drafts.
  * own format (private cases): {id, inquiry, known_names, expected: {codes, signals,
    codes_after_rules, rate_queries, reference_price_pln}}.
`known_names` is {fixly_header, email_sender, signature, phones, emails}.

Layer (b) (private cases with `codes_after_rules`): extraction -> rule engine -> codes and price.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from core.assumptions import apply_rules
from core.catalog.models import Catalog
from core.domain.models import JobSpec, Profile
from core.llm.extraction import (
    PROMPT_NAME,
    ExtItem,
    ExtractionError,
    ExtractionResult,
    ExtRateQuery,
    ExtRoom,
    extract_jobspec,
    invalid_entries,
    violation_category,
)
from core.llm.provider import LLMOutputError, LLMProvider, Usage
from core.pricing import PricingError, price_job
from core.privacy import NameSources, Redacted, redact
from core.quantity import QuantityError


@dataclass(frozen=True)
class EvalCase:
    id: str
    origin: str  # "synthetic" or "private"
    labels_status: str
    inquiry: str
    names: NameSources
    phones: tuple[str, ...]
    emails: tuple[str, ...]
    expected_codes: frozenset[str]  # layer (a)
    expected_signals: frozenset[str] = frozenset()
    expected_floor_m2: dict[str, float] = field(default_factory=dict)
    expected_rate_queries: frozenset[str] = frozenset()
    codes_after_rules: frozenset[str] | None = None  # layer (b)
    reference_price_pln: float | None = None
    room_names: tuple[str, ...] = ()
    # Recommended vs cheaper line, and options outside the total. Labels only: the extractor
    # is not scored on them, and pricing keeps them out of the sum.
    expected_variants: tuple[dict[str, str], ...] = ()
    expected_optional_codes: frozenset[str] = frozenset()
    review_notes: tuple[str, ...] = ()
    expected_open_questions: tuple[str, ...] = ()


@dataclass
class CaseResult:
    id: str
    schema_valid: bool
    number_guard_violations: int
    pii_leaks: list[str] = field(default_factory=list)
    precision: float | None = None
    recall: float | None = None
    signal_recall: float | None = None
    floor_error_pct: float | None = None
    rate_query_recall: float | None = None
    derived: list[str] = field(default_factory=list)  # numbers core recomputed (guard v2)
    open_questions: list[str] = field(default_factory=list)
    guard_categories: dict[str, int] = field(default_factory=dict)
    codes_valid: bool = True  # every code in the spec exists in the catalog (hard)
    sum_ok: bool = True  # priced quote: total == sum of included lines (hard)
    priced: bool | None = None  # None: not tried. False: quantities could not be resolved
    invalid_items: int = 0  # invented codes, bases, flags, rooms, signals (validator v2)
    b_precision: float | None = None
    b_recall: float | None = None
    b_missing: list[str] = field(default_factory=list)
    b_extra: list[str] = field(default_factory=list)
    price_pln: float | None = None
    price_delta_pct: float | None = None
    seconds: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    missing: list[str] = field(default_factory=list)
    extra: list[str] = field(default_factory=list)
    issues: list[str] = field(default_factory=list)


def _strip_custom(code: str) -> str:
    return code.removeprefix("custom_")


def _names(raw: object) -> tuple[NameSources, tuple[str, ...], tuple[str, ...]]:
    """`known_names` dict. A plain list is accepted too (all treated as Fixly names)."""
    if isinstance(raw, list):
        return NameSources(fixly_header=tuple(str(x) for x in raw)), (), ()
    d = dict(raw) if isinstance(raw, dict) else {}
    ns = NameSources(
        fixly_header=tuple(d.get("fixly_header", ())),
        email_sender=tuple(d.get("email_sender", ())),
        signature=tuple(d.get("signature", ())),
    )
    return ns, tuple(d.get("phones", ())), tuple(d.get("emails", ()))


def load_case(path: Path, origin: str) -> EvalCase:
    raw = json.loads(path.read_text(encoding="utf-8"))
    names, phones, emails = _names(raw.get("known_names", {}))
    if "case_id" in raw:  # synthetic format
        lines = raw["expected_scope_codes"]
        return EvalCase(
            id=raw["case_id"],
            origin=origin,
            labels_status=raw.get("labels_status", "unknown"),
            inquiry=raw["source"]["inquiry_text"],
            names=names,
            phones=phones,
            emails=emails,
            expected_codes=frozenset(_strip_custom(x["code"]) for x in lines if not x["assumed"]),
            room_names=tuple(r["name"] for r in raw.get("rooms", ())),
            expected_variants=tuple(raw.get("expected_variants", ())),
            expected_optional_codes=frozenset(
                _strip_custom(o["code"]) for o in raw.get("expected_optional_lines", ())
            ),
            review_notes=tuple(raw.get("review_notes", ())),
            expected_open_questions=tuple(raw.get("expected_open_questions", ())),
        )
    exp = raw["expected"]
    after = exp.get("codes_after_rules")
    return EvalCase(
        id=raw["id"],
        origin=origin,
        labels_status=raw.get("labels_status", "unknown"),
        inquiry=raw["inquiry"],
        names=names,
        phones=phones,
        emails=emails,
        expected_codes=frozenset(exp["codes"]),
        expected_signals=frozenset(exp.get("signals", ())),
        expected_floor_m2={k: float(v) for k, v in exp.get("floor_m2", {}).items()},
        expected_rate_queries=frozenset(exp.get("rate_queries", ())),
        codes_after_rules=None if after is None else frozenset(after),
        reference_price_pln=exp.get("reference_price_pln"),
    )


def load_cases(directory: Path, origin: str = "synthetic") -> list[EvalCase]:
    return [load_case(p, origin) for p in sorted(directory.glob("*.json"))]


def redact_case(case: EvalCase) -> Redacted:
    return redact(case.inquiry, case.names.all(case.inquiry))


def find_pii_leaks(case: EvalCase, redacted_text: str) -> list[str]:
    """Known identifiers (names, phones, e-mails) that survived redaction. Empty is good."""
    leaks: list[str] = []
    low = redacted_text.casefold()
    squeezed = re.sub(r"[\s\-.]", "", redacted_text)
    names = list(case.names.all(case.inquiry))
    for name in names:
        for part in re.split(r"[\s<>@]+", name):
            part = part.strip(".,")
            if len(part) < 3 or "." in part:
                continue
            stem = part[: max(4, len(part) - 2)] if len(part) > 4 else part
            if re.search(r"\b" + re.escape(stem.casefold()) + r"\w*", low):
                leaks.append(f"name:{part}")
    for phone in case.phones:
        digits = re.sub(r"\D", "", phone)[-9:]
        if digits and digits in squeezed:
            leaks.append("phone")
    leaks += [f"email:{e}" for e in case.emails if e.casefold() in low]
    return sorted(set(leaks))


def _prf(expected: frozenset[str], got: frozenset[str]) -> tuple[float, float]:
    tp = len(expected & got)
    precision = tp / len(got) if got else (1.0 if not expected else 0.0)
    recall = tp / len(expected) if expected else 1.0
    return precision, recall


def run_case(
    case: EvalCase,
    catalog: Catalog,
    provider: LLMProvider,
    validator: str = "v2",
    prompt: str = PROMPT_NAME,
    guard: str = "v2",
) -> CaseResult:
    redacted = redact_case(case)
    res = CaseResult(
        case.id,
        schema_valid=True,
        number_guard_violations=0,
        pii_leaks=find_pii_leaks(case, redacted.text),
    )
    before = (provider.usage.seconds, provider.usage.input_tokens, provider.usage.output_tokens)
    try:
        spec, _raw = extract_jobspec(
            redacted.text, catalog, provider, case.id, validator, prompt, guard
        )
    except ExtractionError as exc:
        n_guard = sum(1 for i in exc.issues if i.startswith("number guard"))
        # A number-guard stop is a correct refusal to accept the output, not a broken schema.
        res.schema_valid = n_guard == len(exc.issues)
        res.number_guard_violations = n_guard
        for i in exc.issues:
            if i.startswith("number guard"):
                cat = violation_category(i)
                res.guard_categories[cat] = res.guard_categories.get(cat, 0) + 1
        res.issues = exc.issues
        _usage(res, provider, before)
        return res
    except LLMOutputError as exc:
        res.schema_valid = False
        res.issues = [f"llm: {exc}"]
        _usage(res, provider, before)
        return res
    _usage(res, provider, before)

    res.derived = list(spec.derived)
    res.open_questions = list(spec.open_questions)
    known = {i.code for i in catalog.items}
    res.codes_valid = all(i.code in known for i in spec.scope)
    _check_pricing(res, spec, catalog)
    got = frozenset(i.code for i in spec.scope)
    invalid = invalid_entries(spec.unmapped_items)
    res.invalid_items = len(invalid)
    invented = sum(1 for u in invalid if u.startswith("code:"))  # counted as false positives
    res.precision, res.recall = _prf(case.expected_codes, got)
    if invented and got:
        res.precision = len(case.expected_codes & got) / (len(got) + invented)
    elif invented and not got:
        res.precision = 0.0
    res.missing = sorted(case.expected_codes - got)
    res.extra = sorted(got - case.expected_codes)
    if case.expected_signals:
        res.signal_recall = _prf(case.expected_signals, frozenset(spec.signals))[1]
    if case.expected_rate_queries:
        res.rate_query_recall = _prf(case.expected_rate_queries, frozenset(spec.rate_queries))[1]

    errs: list[float] = []
    for room in spec.rooms:
        want = case.expected_floor_m2.get(room.name)
        if want and room.floor_area_m2 is not None:
            errs.append(abs(float(room.floor_area_m2) - want) / want * 100)
    if errs:
        res.floor_error_pct = sum(errs) / len(errs)

    if case.codes_after_rules is not None:  # layer (b): rule engine on top of the extraction
        full = apply_rules(spec)
        after = frozenset(i.code for i in full.scope)
        res.b_precision, res.b_recall = _prf(case.codes_after_rules, after)
        res.b_missing = sorted(case.codes_after_rules - after)
        res.b_extra = sorted(after - case.codes_after_rules)
        if case.reference_price_pln:
            try:
                quote = price_job(full, catalog, Profile.STANDARD, quote_id=case.id)
            except (ValueError, KeyError) as exc:
                res.issues.append(f"pricing failed: {exc}")
            else:
                res.price_pln = float(quote.total)
                res.price_delta_pct = (res.price_pln - case.reference_price_pln) / (
                    case.reference_price_pln * 0.01
                )
    return res


def _check_pricing(res: CaseResult, spec: JobSpec, catalog: Catalog) -> None:
    """Deterministic check on every extraction: it prices, and the total is the sum of lines."""
    try:
        quote = price_job(apply_rules(spec), catalog, Profile.STANDARD, quote_id=res.id)
    except (QuantityError, PricingError):
        res.priced = False  # a model-quality problem (missing room or dimension), not a code bug
        return
    except ValueError:  # pydantic ValidationError: Quote refused total != sum of lines
        res.priced, res.sum_ok = True, False
        return
    res.priced = True
    res.sum_ok = quote.total == sum((ln.amount for ln in quote.lines if ln.included), Decimal(0))


def _usage(res: CaseResult, provider: LLMProvider, before: tuple[float, int, int]) -> None:
    u = provider.usage
    res.seconds = u.seconds - before[0]
    res.tokens_in = u.input_tokens - before[1]
    res.tokens_out = u.output_tokens - before[2]


def run_suite(
    cases: list[EvalCase],
    catalog: Catalog,
    provider: LLMProvider,
    progress: Callable[[str], None] | None = None,
    validator: str = "v2",
    prompt: str = PROMPT_NAME,
    guard: str = "v2",
) -> list[CaseResult]:
    out: list[CaseResult] = []
    for c in cases:
        r = run_case(c, catalog, provider, validator, prompt, guard)
        out.append(r)
        if progress:
            progress(
                f"{c.id}: schema={'ok' if r.schema_valid else 'FAIL'} "
                f"recall={r.recall} {r.seconds:.1f}s"
            )
    return out


def hard_gates(results: list[CaseResult]) -> dict[str, bool]:
    """Deterministic code. These block CI and phases."""
    return {
        "sum = sum of lines (every priced extraction)": all(r.sum_ok for r in results),
        "PII: no known identifier survives redaction": all(not r.pii_leaks for r in results),
        "catalog codes valid in every extraction": all(r.codes_valid for r in results),
    }


def info_gates(results: list[CaseResult]) -> dict[str, bool]:
    """Model quality. Reported, never blocking (decision 2026-12-06)."""
    return {
        "schema validity 100%": all(r.schema_valid for r in results),
        "number guard 0 violations": all(r.number_guard_violations == 0 for r in results),
    }


def gates(results: list[CaseResult]) -> dict[str, bool]:
    return {**hard_gates(results), **info_gates(results)}


def oracle_from_labels(case: EvalCase) -> ExtractionResult:
    """What a perfect layer-(a) extractor returns, with no numbers. Plumbing checks only."""
    return ExtractionResult(
        rooms=[ExtRoom(name=n) for n in case.room_names[:1]],
        scope=[ExtItem(code=c, basis="each") for c in sorted(case.expected_codes)],
        rate_queries=[ExtRateQuery(code=c) for c in sorted(case.expected_rate_queries)],
    )


def _mean(xs: list[float]) -> str:
    return f"{sum(xs) / len(xs):.2f}" if xs else "n/a"


def _f(x: float | None, nd: int = 2) -> str:
    return "n/a" if x is None else f"{x:.{nd}f}"


def write_report(
    results: list[CaseResult],
    cases: list[EvalCase],
    provider_name: str,
    suite: str,
    out_dir: Path,
    plumbing_only: bool,
    usage: Usage | None = None,
    model: str = "",
    run_label: str = "",
    provider_notes: object | None = None,
    validator: str = "v2",
    prompt: str = PROMPT_NAME,
    guard: str = "v2",
) -> Path:
    by_id = {c.id: c for c in cases}
    statuses = sorted({c.labels_status for c in cases})
    lines = [f"# Eval: extraction, suite {suite}, provider {provider_name}", ""]
    lines.append(
        f"Date: {date.today().isoformat()}. Cases: n={len(results)}. "
        f"Prompt: {prompt}. Validator: {validator}. Number guard: {guard}. "
        f"Label status: {', '.join(statuses)}."
    )
    lines += [
        "",
        f"> **{run_label or 'Run'}.** Labels are drafts (synthetic labels: "
        "`draft_by_model_needs_dawid_review`). Per-case rows are the result. "
        "Means are for orientation only.",
    ]
    if plumbing_only:
        lines += [
            "",
            "> **PLUMBING ONLY.** The fake provider returns the expected answer. "
            "These numbers test the harness, not the model. Do not quote them.",
        ]
    if usage is not None and usage.calls:
        cost = usage.cost_usd(model)
        cost_s = "0 (local)" if model_is_local(provider_name) else _cost(cost)
        lines += [
            "",
            "## Cost and time",
            "",
            f"- Model: {model}. Calls: {usage.calls}. Retries: {usage.retries}.",
            f"- Tokens: {usage.input_tokens} in, {usage.output_tokens} out. Cost: {cost_s}.",
            f"- Wall time: {usage.seconds:.1f} s ({usage.seconds / usage.calls:.1f} s per call).",
        ]
    notes = list(getattr(provider_notes, "notes", [])) if provider_notes is not None else []
    if notes:
        lines += ["", "## Provider notes", ""] + [f"- {n}" for n in notes]
    lines += ["", "## Hard gates (deterministic code, block CI)", ""]
    lines += [f"- {'PASS' if ok else 'FAIL'}: {name}" for name, ok in hard_gates(results).items()]
    lines += ["", "## Model-quality gates (informational, do not block)", ""]
    lines += [f"- {'PASS' if ok else 'FAIL'}: {name}" for name, ok in info_gates(results).items()]
    cats: dict[str, int] = {}
    for r in results:
        for k, n in r.guard_categories.items():
            cats[k] = cats.get(k, 0) + n
    if cats:
        lines += [
            "",
            "Number guard violations by cause: "
            + ", ".join(f"{k} {n}" for k, n in sorted(cats.items()))
            + ".",
        ]
    derived_n = sum(len(r.derived) for r in results)
    if derived_n:
        lines += ["", f"Numbers recomputed by core (guard v2, derived): {derived_n}."]
        lines += [f"- {r.id}: {d}" for r in results for d in r.derived]
    if any(r.open_questions for r in results):
        lines += ["", "## Open questions: model vs labels (synthetic cases only)", ""]
        lines += ["| case | model | labels |", "|---|---|---|"]
        for r in results:
            c = by_id[r.id]
            if c.origin == "synthetic":
                lines.append(
                    f"| {r.id} | {len(r.open_questions)} | {len(c.expected_open_questions)} |"
                )
        lines += ["", "Questions the model asked (redacted synthetic text, for review):", ""]
        for r in results:
            if by_id[r.id].origin == "synthetic":
                lines += [f"- {r.id}: {q}" for q in r.open_questions]
    unpriced = [r.id for r in results if r.priced is False]
    if unpriced:
        lines += [
            "",
            "Extractions that could not be priced (missing room or dimension): "
            + ", ".join(unpriced)
            + ".",
        ]
    lines += ["", "## Layer (a): extraction, per case", ""]
    lines += [
        "| case | schema | guard | invalid | PII | prec. | recall | rate-q | s | tok in/out |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    for r in results:
        lines.append(
            f"| {r.id} | {'ok' if r.schema_valid else 'FAIL'} | {r.number_guard_violations} | "
            f"{r.invalid_items} | {len(r.pii_leaks)} | {_f(r.precision)} | {_f(r.recall)} | "
            f"{_f(r.rate_query_recall)} | "
            f"{r.seconds:.1f} | {r.tokens_in}/{r.tokens_out} |"
        )
    lines.append(
        "| **mean** | | | | | "
        f"{_mean([r.precision for r in results if r.precision is not None])} | "
        f"{_mean([r.recall for r in results if r.recall is not None])} | | "
        f"{_mean([r.seconds for r in results])} | |"
    )
    b = [r for r in results if r.b_recall is not None]
    if b:
        lines += ["", "## Layer (b): after the rule engine, price vs reference", ""]
        lines += [
            "| case | precision | recall | price | reference | delta % |",
            "|---|---|---|---|---|---|",
        ]
        for r in b:
            ref = by_id[r.id].reference_price_pln
            lines.append(
                f"| {r.id} | {_f(r.b_precision)} | {_f(r.b_recall)} | {_f(r.price_pln, 0)} | "
                f"{_f(ref, 0)} | {_f(r.price_delta_pct, 1)} |"
            )
        lines.append("")
        lines.append(
            "The reference is a measurement of the real price, not a target. Rates were not tuned."
        )
    problems = [r for r in results if r.missing or r.extra or r.issues or r.pii_leaks]
    if problems:
        lines += ["", "## Misses and issues", ""]
        for r in problems:
            extra = (
                f", b-missing {r.b_missing}, b-extra {r.b_extra}" if r.b_recall is not None else ""
            )
            lines.append(
                f"- {r.id}: missing {r.missing}, extra {r.extra}, PII {r.pii_leaks}, "
                f"issues {r.issues}{extra}"
            )
    lines += [
        "",
        "## Limitations",
        "",
        f"- n = {len(results)}. Too small for rates. Read the per-case rows.",
        "- Synthetic labels are drafts by a model and need Dawid's review. Layer (a) = lines "
        "marked `assumed: false`. Not final.",
        "- Synthetic inquiries share their author's style. Case A is the only real one.",
        "- Price delta is covered for case A only. Other cases: extraction only.",
        "- Case A has two label layers: (a) what the client said, (b) after the rule engine.",
        "- PII check counts known names, phones and e-mails from the case file. "
        "A name nobody listed would not be seen.",
    ]
    out_dir.mkdir(parents=True, exist_ok=True)
    slug = provider_name.replace(":", "_").replace("/", "_")
    extra = "" if validator == "v1" else f"-{validator}"
    if guard == "v1":
        extra += "-guard1"
    if prompt != PROMPT_NAME:
        extra += "-" + prompt.split(".")[-1]
    if any("thinking: on" in n for n in notes):
        extra += "-think"
    path = out_dir / f"{date.today().isoformat()}-{suite}-{slug}{extra}.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def model_is_local(provider_name: str) -> bool:
    return provider_name.startswith("ollama:")


def _cost(c: float | None) -> str:
    return "n/a" if c is None else f"${c:.4f}"
