"""Fixly message and PDF document: structure, number guard, privacy, sum integrity."""

from decimal import Decimal
from pathlib import Path

import pytest

from core.catalog import load_catalog
from core.catalog.models import Catalog
from core.domain import JobSpec, Quote
from core.evalkit.samples import quote_from_labels
from core.llm import FakeProvider
from core.render import ClientInfo, DocumentOptions, RenderConfig, build_document, render_fixly
from core.render.document import DocumentError, check
from core.render.fixly import FixlyGuardError, FixlyProse
from core.render.format import money, number_tokens
from core.render.pdf import render_html

ROOT = Path(__file__).resolve().parents[3]
Fx = tuple[Catalog, JobSpec, Quote]
CLIENT = ClientInfo(first_name="Anna", city="Gdańsk", district="Matarnia")


@pytest.fixture(scope="module")
def s02(example_path: Path) -> Fx:
    cat = load_catalog(example_path)
    spec, quote, raw = quote_from_labels(ROOT / "eval/synthetic/S02.json", cat)
    return cat, spec, quote


@pytest.fixture(scope="module")
def s03(example_path: Path) -> Fx:
    cat = load_catalog(example_path)
    spec, quote, _ = quote_from_labels(ROOT / "eval/synthetic/S03.json", cat)
    return cat, spec, quote


def test_money_format() -> None:
    assert money(Decimal("9650")) == "9 650,00"
    assert money(Decimal("9650"), cents=False) == "9 650"
    assert number_tokens("9 650 zł i 4 m2") == ["9650", "4"]


def test_fixly_structure_and_total(s02: Fx) -> None:
    cat, spec, quote = s02
    msg = render_fixly(quote, spec, cat, CLIENT, deadline_sentence="Start w przyszłym miesiącu.")
    t = msg.text
    assert t.startswith("Dzień dobry Pani Anno,")
    assert "w Gdańsku (Matarnia)" in t
    assert f"wynosi: {money(quote.total, cents=False)} zł." in t
    assert t.index("Przyjęte założenia") < t.index("Ważne informacje") < t.index("Pozdrawiam")
    assert t.endswith("Dariusz\nGlazur-Dar")
    assert msg.body_chars <= 1200
    assert t.count("\n- ") <= 4 + 4 + 0 and "Start w przyszłym miesiącu." in t


def test_fixly_deadline_is_never_guessed(s02: Fx) -> None:
    cat, spec, quote = s02
    msg = render_fixly(quote, spec, cat, CLIENT)
    assert "Termin" not in msg.text and "[" not in msg.text
    assert any("terminu" in w for w in msg.warnings)


def test_fixly_hides_profile_and_signals(s02: Fx) -> None:
    cat, spec, quote = s02
    t = render_fixly(quote, spec, cat, CLIENT).text.lower()
    assert "premium" not in t and "standard" not in t and "profil" not in t


def test_fixly_variant_sentence_has_cheaper_total(s03: Fx) -> None:
    cat, spec, quote = s03
    msg = render_fixly(quote, spec, cat, CLIENT, deadline_sentence="Termin do ustalenia.")
    assert quote.variants
    assert money(quote.variants[0].cheaper_total, cents=False) in msg.text
    assert quote.variants[0].cheaper_total < quote.total


def test_pdf_document_sums(s02: Fx, s03: Fx) -> None:
    for cat, spec, quote in (s02, s03):
        doc = build_document(quote, spec, cat, RenderConfig(), CLIENT, DocumentOptions())
        assert (
            sum((g.subtotal for g in doc.groups), Decimal(0))
            + sum((s.amount for s in doc.summary if s.kind != "group"), Decimal(0))
            == quote.total
        )
        assert doc.total == quote.total


def test_pdf_check_catches_broken_total(s02: Fx) -> None:
    cat, spec, quote = s02
    doc = build_document(quote, spec, cat)
    doc.total += Decimal(1)
    with pytest.raises(DocumentError):
        check(doc)


def test_pdf_html_sections_and_privacy(s03: Fx) -> None:
    cat, spec, quote = s03
    cfg = RenderConfig()
    doc = build_document(quote, spec, cat, cfg, CLIENT, DocumentOptions(show_why_us=True))
    html = render_html(doc, cfg)
    for part in (
        "Oferta i kosztorys prac",
        "Dlaczego warto",
        "Cena jedn.",
        "SUMA",
        "Warianty",
        "Opcje poza sumą",
        "Przyjęte założenia",
        "Warunki",
        "obmiar",
        "Wykonawca (data",
    ):
        assert part in html, part
    assert "Gdańsk" in html
    assert "premium" not in html.lower() and "profil" not in html.lower()
    assert "Dla klienta" not in html


def test_pdf_why_us_and_intro_off_by_default(s02: Fx) -> None:
    cat, spec, quote = s02
    html = render_html(build_document(quote, spec, cat), RenderConfig())
    assert "Dlaczego warto" not in html


def test_contractor_name_has_no_placeholder(s02: Fx) -> None:
    cat, spec, quote = s02
    doc = build_document(quote, spec, cat)
    assert doc.contractor.startswith("Dariusz GlazurDar")
    assert not doc.warnings


def test_client_info_repr_hides_data() -> None:
    assert "Anna" not in repr(CLIENT)


# --- review fixes (Dawid + Claude, 2026-12-07) ---


def _pricing(spec: JobSpec, cat: Catalog, **kw: object) -> Quote:
    from core.domain import Profile
    from core.pricing import price_job

    return price_job(spec, cat, Profile.STANDARD, quote_id="t", **kw)  # type: ignore[arg-type]


def test_internal_notes_never_reach_the_render(s03: Fx) -> None:
    cat, spec, quote = s03
    html = render_html(build_document(quote, spec, cat, RenderConfig(), CLIENT), RenderConfig())
    msg = render_fixly(quote, spec, cat, CLIENT, deadline_sentence="Termin do ustalenia.").text
    internal = [ln.internal_note for ln in quote.lines if ln.internal_note]
    internal += [o.internal_note for o in quote.optional_lines if o.internal_note]
    assert internal, "fixture must carry internal notes"
    for text in internal:
        assert text not in html and text not in msg
    for banned in ("pozycja ręczna", "research", "Nie wliczac"):
        assert banned not in html and banned not in msg


def test_scope_item_note_becomes_internal(example_path: Path) -> None:
    from core.domain import ScopeItem

    cat = load_catalog(example_path)
    spec = JobSpec(
        inquiry_id="i", scope=(ScopeItem(code="gladz", qty=Decimal(10), note="tajna uwaga"),)
    )
    line = next(ln for ln in _pricing(spec, cat).lines if ln.code == "gladz")
    assert line.note is None and line.internal_note == "tajna uwaga"


def test_tile_name_follows_the_modifier(example_path: Path) -> None:
    from core.domain import ScopeItem

    cat = load_catalog(example_path)

    def name(flag: str | None, fmt: str | None = None) -> str:
        item = ScopeItem(
            code="plytki_podloga",
            qty=Decimal(4),
            flags=(flag,) if flag else (),
            tile_format=fmt,
        )
        spec = JobSpec(inquiry_id="i", scope=(item,))
        return next(ln.name for ln in _pricing(spec, cat).lines if ln.code == "plytki_podloga")

    assert "(do 60x60)" in name(None)
    big = name("large_format", "60x120")
    assert big == "Układanie płytek wielkoformatowych na podłodze (60x120)"
    assert "jodełkę" in name("pattern_tiles") and "mozaiki" in name("mosaic")
    assert "do 60x60" not in big


def test_rounding_goes_down_to_fifty(example_path: Path) -> None:
    from core.domain import ScopeItem

    cat = load_catalog(example_path)
    for qty in (7, 9, 11, 13, 17):
        spec = JobSpec(inquiry_id="i", scope=(ScopeItem(code="gladz", qty=Decimal(qty)),))
        q = _pricing(spec, cat)
        exact = sum((ln.amount for ln in q.lines if ln.kind.value != "rounding"), Decimal(0))
        assert q.total <= exact and q.total % 50 == 0 and exact - q.total < 50


def test_developer_state_excludes_pipe_chasing() -> None:
    from core.assumptions import Signal, apply_rules

    sig = (Signal.DEVELOPER_STATE.value, Signal.PIPES_UNKNOWN.value)
    codes = {a.code for a in apply_rules(JobSpec(inquiry_id="i", signals=sig)).assumptions}
    assert "developer_plumbing" in codes and "pipes_chasing" not in codes
    old = (Signal.PIPES_UNKNOWN.value,)
    assert "pipes_chasing" in {
        a.code for a in apply_rules(JobSpec(inquiry_id="i", signals=old)).assumptions
    }


def test_assumption_dedupe_keeps_one_per_topic() -> None:
    from core.assumptions.dedupe import dedupe_assumptions
    from core.domain import Assumption, Confidence

    def a(code: str, text: str) -> Assumption:
        return Assumption(code=code, text=text, reason="", confidence=Confidence.MEDIUM)

    out = dedupe_assumptions(
        [
            a("walls_untiled", "Ściany bez płytek: gładź i malowanie dwukrotne."),
            a("developer_plaster", "Zakładamy gładź i szlif na ścianach bez płytek."),
            a("x", "Zakładamy gładź i szlif na ścianach bez płytek, tak jak pisze klient."),
            a("other", "Płytki o długim boku 120 cm."),
        ],
        frozenset({"walls_untiled", "developer_plaster"}),
    )
    assert [x.code for x in out] == ["developer_plaster", "other"]


def test_investor_row_and_group_names(s02: Fx, s03: Fx) -> None:
    cat, spec, quote = s02
    named = ClientInfo(first_name="Anna", last_name="Nowak", city="Gdynia")
    html = render_html(build_document(quote, spec, cat, RenderConfig(), named), RenderConfig())
    assert "Inwestor" in html and "Anna Nowak" in html and "Dla</td>" not in html
    anon = render_html(
        build_document(quote, spec, cat, RenderConfig(), ClientInfo()), RenderConfig()
    )
    assert "Inwestor</td>" not in anon
    # S02 is a developer flat: no demolition, so no "demontaż" in the group title.
    assert "Przygotowanie podłoża" in html and "Przygotowanie i demontaż" not in html
    cat3, spec3, quote3 = s03
    assert not any(ln.code == "skuwanie_plytek" for ln in quote3.lines)


def test_silicone_is_kpl_in_tiles_section(s02: Fx) -> None:
    cat, spec, quote = s02
    doc = build_document(quote, spec, cat)
    tiles = next(g for g in doc.groups if g.name == "Płytki")
    row = next(r for r in tiles.rows if "ilikon" in r.name)
    assert row.unit == "kpl."


def test_timeline_shows_only_when_given(s02: Fx) -> None:
    cat, spec, quote = s02
    cfg = RenderConfig()
    off = render_html(build_document(quote, spec, cat), cfg)
    on = render_html(
        build_document(
            quote, spec, cat, options=DocumentOptions(timeline="3 tygodnie od akceptacji")
        ),
        cfg,
    )
    assert "Termin i czas realizacji" not in off and "3 tygodnie" in on


def test_terms_and_why_us_wording(example_path: Path) -> None:
    cat = load_catalog(example_path)
    assert any("10% rabatem sklepu budowlanego" in t for t in cat.terms)
    assert "Przejrzysty kosztorys z cenami jednostkowymi." in RenderConfig().why_us
    assert not any("żeby każdy mógł" in t for t in RenderConfig().why_us)


def test_terms_and_signature_stay_together(s02: Fx) -> None:
    cat, spec, quote = s02
    html = render_html(build_document(quote, spec, cat), RenderConfig())
    css = html[: html.index("</style>")]
    assert ".keep" in css and "page-break-inside: avoid" in css
    start = html.index('<div class="keep">')
    assert html.index("Warunki") > start and html.index('class="sign"') > start


# --- Fixly review round 2 ---

_ALL_GROUPS = (
    "przygotowanie podłoża, hydroizolację, układanie płytek, montaż kabiny, oświetlenie, "
    "wylewkę i winyl oraz gładź i malowanie"
)


def _msg(fx: Fx, client: ClientInfo, **kw: object) -> str:
    cat, spec, quote = fx
    return render_fixly(quote, spec, cat, client, **kw).text  # type: ignore[arg-type]


def test_forms_of_address_are_consistent(s02: Fx, s03: Fx) -> None:
    f = _msg(s02, ClientInfo(first_name="Anna"))
    assert f.startswith("Dzień dobry Pani Anno,") and "na Pani zgłoszenie" in f
    assert "Pani odpowiada" in f and "Państw" not in f
    m = _msg(s02, ClientInfo(first_name="Tomek"))
    assert m.startswith("Dzień dobry Panie Tomku,") and "na Pana zgłoszenie" in m
    assert "Panu odpowiada" in m and "Państw" not in m
    for anon in (ClientInfo(), ClientInfo(first_name="Xyzzy")):
        t = _msg(s03, anon)
        assert t.startswith("Dzień dobry,\n") and "na Państwa zgłoszenie" in t
        assert "Państwu odpowiada" in t and "Pani" not in t and "Pana" not in t


def test_name_tables_are_large_enough() -> None:
    from core.render.polish import FEMALE, MALE, addressee, locative

    assert len(MALE) >= 100 and len(FEMALE) >= 100
    assert addressee("Kasia") == ("f", "Kasiu") and addressee("Maria") == ("f", "Mario")
    assert addressee("  piotr ") == ("m", "Piotrze") and addressee("Zażółć") is None
    assert locative("Gdynia") == "w Gdyni" and locative("Wrocław") == "w miejscowości Wrocław"
    assert locative(None) is None


def test_greeting_can_be_overridden_in_review(s02: Fx) -> None:
    t = _msg(s02, CLIENT, greeting="Dzień dobry Pani Aniu,")
    assert t.startswith("Dzień dobry Pani Aniu,")
    from core.graph import ReviewDecision

    d = ReviewDecision(action="edit", greeting="Cześć", timeline="Start w maju.")
    assert d.greeting == "Cześć" and d.timeline == "Start w maju."


def test_job_type_names_the_job(s02: Fx, s03: Fx) -> None:
    assert "dotyczące remontu łazienki" in _msg(s02, CLIENT)
    t = _msg(s03, ClientInfo(city="Gdynia"))
    assert "dotyczące wykończenia mieszkania" in t and "remontu łazienki" not in t


def test_rate_query_gets_its_own_paragraph(example_path: Path) -> None:
    from core.domain import ScopeItem

    cat = load_catalog(example_path)
    spec = JobSpec(
        inquiry_id="i",
        scope=(ScopeItem(code="gladz", qty=Decimal(20)),),
        rate_queries=("malowanie_2x",),
    )
    quote = _pricing(spec, cat)
    t = render_fixly(quote, spec, cat, CLIENT).text
    rate = money(cat.item("malowanie_2x").standard, cents=False)
    line = f"Malowanie sufitów: {rate} zł/m2 (cena za samo malowanie, bez gładzi)."
    assert f"\n\n{line}\n\n" in t


def test_variant_and_option_sentences(s03: Fx) -> None:
    cat, spec, quote = s03
    t = _msg(s03, ClientInfo())
    cheaper = money(quote.variants[0].cheaper_total, cents=False)
    assert (
        "Pod winyl zalecam wylewkę samopoziomującą. "
        f"Tańsza opcja to szlif i szpachlowanie, wtedy suma wynosi {cheaper} zł." in t
    )
    opt = money(quote.optional_lines[0].amount, cents=False)
    assert f"Mogę też zamontować zabudowę kuchenną: {opt} zł, poza powyższą sumą." in t
    assert "IKEA" not in t
    html = render_html(build_document(quote, spec, cat), RenderConfig())
    assert "poza wyceną" not in html and "Kuchnia: tylko" in html


def test_pdf_groups_are_unbreakable_blocks(s03: Fx) -> None:
    cat, spec, quote = s03
    doc = build_document(quote, spec, cat)
    html = render_html(doc, RenderConfig())
    assert html.count('<div class="group">') == len(doc.groups)
    assert ".group { break-inside: avoid" in html
    for g in doc.groups:  # the subtotal row lives in the same block as its rows
        block = html[html.index(f'<tr class="grp"><td colspan="6">{g.name}') :]
        assert block.index("Razem: " + g.name) < block.index("</div>")


def test_pdf_file_is_a_real_pdf(s03: Fx, tmp_path: Path) -> None:
    from core.render.pdf import available_engine, html_to_pdf

    if available_engine() is None:
        pytest.skip("Chromium is not installed: uv run python -m playwright install chromium")
    cat, spec, quote = s03
    out = tmp_path / "x.pdf"
    assert html_to_pdf(render_html(build_document(quote, spec, cat)), out) == "playwright"
    assert out.read_bytes().startswith(b"%PDF") and out.stat().st_size > 5000


# --- Fixly round 3: deterministic scope sentence, first person, rate context ---


def _scope(fx: Fx) -> str:
    from core.render.scope import scope_sentence

    cat, spec, quote = fx
    return scope_sentence(quote, spec, cat)


def test_scope_sentence_without_a_model(s02: Fx, s03: Fx) -> None:
    s2 = _scope(s02)
    assert "układanie płytek wielkoformatowych 60x120cm na podłodze i ścianach" in s2
    assert "montaż prysznica walk-in z odpływem liniowym" in s2 and "pełną hydroizolację" in s2
    assert "oraz" in s2 and "otwór" not in s2 and "silikon" not in s2
    from core.render.scope import MAX_PHRASES, scope_phrases

    s3 = _scope(s03)
    assert len(scope_phrases(s03[2], s03[1], s03[0])) <= MAX_PHRASES
    assert "podłogę winylową" in s3 and "montaż drzwi wewnętrznych" in s3
    assert "prace elektryczne (oświetlenie, osprzęt, nowe punkty)" in s3
    assert "biały montaż łazienki z zabudową stelaża WC i przeróbką punktu wod-kan" in s3
    assert s3.count("zabudow") == 1 or s3.count("zabudową stelaża") == 1
    assert s3.count(" oraz ") == 2 or s3.rsplit(" oraz ", 1)[1].count(",") == 0
    for fx in (s02, s03):
        t = render_fixly(fx[2], fx[1], fx[0], CLIENT)
        assert t.used_fallback_prose  # True means: deterministic sentence


def test_scope_sentence_matches_the_case_a_shape(example_path: Path) -> None:
    from core.domain import Room, ScopeItem

    cat = load_catalog(example_path)
    room = Room(
        name="łazienka", floor_area_m2=Decimal("4.79"), tiled_walls_m=(Decimal(2), Decimal(1))
    )
    codes = [
        "gruntowanie",
        "hydroizolacja",
        "plytki_podloga",
        "plytki_sciana",
        "szlif_45",
        "otwor_w_plytce",
        "stelaz_wc",
        "zabudowa_plyty",
        "odplyw_liniowy",
        "spadki_prysznic",
        "montaz_kabiny",
        "lampa",
        "led_profil",
        "silikonowanie",
        "malowanie_2x",
    ]
    items = tuple(
        ScopeItem(code=c, qty=Decimal(2), tile_format="60x60" if c.startswith("plytki") else None)
        for c in codes
    )
    spec = JobSpec(inquiry_id="a", rooms=(room,), scope=items)
    from core.render.scope import scope_sentence

    got = scope_sentence(_pricing(spec, cat), spec, cat)
    assert got == (
        "przygotowanie podłoża, pełną hydroizolację, układanie płytek 60x60cm na podłodze "
        "i dwóch ścianach (wraz ze szlifowaniem narożników do 45 stopni), zabudowę stelaża WC, "
        "montaż prysznica walk-in z odpływem liniowym, montaż oświetlenia (w tym profilu LED) "
        "oraz malowanie"
    )


def test_every_catalog_item_has_a_phrase_or_is_minor(example_path: Path) -> None:
    from core.render.scope import MINOR

    for path in (example_path, ROOT / "rates.private.yaml"):
        if not path.exists():
            continue
        missing = [
            i.code
            for i in load_catalog(path).items
            if not i.client_phrase_acc and i.code not in MINOR
        ]
        assert missing == [], (path.name, missing)


def _smooth(fx: Fx, answer: str) -> tuple[str, bool]:
    cat, spec, quote = fx
    msg = render_fixly(
        quote,
        spec,
        cat,
        CLIENT,
        provider=FakeProvider(lambda _: FixlyProse(works_list=answer)),
        smooth=True,
    )
    return msg.text, msg.used_fallback_prose


def test_model_may_only_smooth_the_sentence(s03: Fx) -> None:
    from core.render.scope import scope_phrases

    cat, spec, quote = s03
    phrases = scope_phrases(quote, spec, cat)
    base = _scope(s03)
    head, tail = base.rsplit(" oraz ", 1)
    smooth = f"{head}, a także {tail}"
    text, fb = _smooth(s03, smooth)
    assert not fb and f"Zakres obejmuje {smooth}." in text
    cases = {
        "missing phrase": ", ".join(phrases[:-1]),
        "group name": base + ", hydraulika i biały montaż",
        "repeat": base + ", " + max(phrases, key=len),
        "number": base + " za 9000",
        "profile": base + " w standardzie premium",
    }
    for why, answer in cases.items():
        text, fb = _smooth(s03, answer)
        assert fb and f"Zakres obejmuje {base}." in text, why


def test_smoothing_prompt_holds_no_sums_or_client_data(s03: Fx) -> None:
    cat, spec, quote = s03
    seen: list[str] = []

    def spy(user: str) -> FixlyProse:
        seen.append(user)
        return FixlyProse(works_list="x")

    render_fixly(quote, spec, cat, CLIENT, provider=FakeProvider(spy), smooth=True)
    assert "sentence" in seen[0] and "Anna" not in seen[0] and "Gdańsk" not in seen[0]
    assert money(quote.total, cents=False) not in seen[0]
    no_model = render_fixly(quote, spec, cat, CLIENT, provider=FakeProvider(spy))  # smooth is off
    assert len(seen) == 1 and no_model.used_fallback_prose


def test_number_guard_refuses_a_foreign_number(s02: Fx) -> None:
    from core.render.fixly import _guard

    cat, spec, quote = s02
    with pytest.raises(FixlyGuardError):
        _guard("Razem 777 zł", quote, spec, cat, [])


def test_fixly_is_in_first_person_singular(s02: Fx, s03: Fx) -> None:
    from core.assumptions import Signal, apply_rules
    from core.assumptions.voice import PLURAL_VERB, to_sg

    for fx in (s02, s03):
        t = _msg(fx, CLIENT, deadline_sentence="Start po akceptacji.")
        assert "przygotowałem" in t and not PLURAL_VERB.findall(t), PLURAL_VERB.findall(t)
        assert "Zakładam" in t or "zalecam" in t or "Mogę" in t
    spec = apply_rules(JobSpec(inquiry_id="i", signals=tuple(s.value for s in Signal)))
    assert spec.assumptions
    for a in spec.assumptions:
        assert a.text_fixly and not PLURAL_VERB.findall(a.text_fixly), a.text_fixly
    assert to_sg("Zakładamy winyl, rozliczamy paragony.") == "Zakładam winyl, rozliczam paragony."


def test_pdf_keeps_the_plural_voice(s02: Fx) -> None:
    cat, spec, quote = s02
    html = render_html(build_document(quote, spec, cat), RenderConfig())
    assert "Zakładamy" in html


def test_rate_query_context(example_path: Path) -> None:
    from core.domain import ScopeItem

    cat = load_catalog(example_path)
    spec = JobSpec(
        inquiry_id="i",
        scope=(ScopeItem(code="gladz", qty=Decimal(20)),),
        rate_queries=("malowanie_2x", "gladz"),
        rate_contexts={"malowanie_2x": "w pozostałej części mieszkania"},
    )
    t = render_fixly(_pricing(spec, cat), spec, cat, CLIENT).text
    rate = money(cat.item("malowanie_2x").standard, cents=False)
    assert (
        f"Malowanie sufitów w pozostałej części mieszkania: {rate} zł/m2 "
        "(cena za samo malowanie, bez gładzi)." in t
    )
    assert "Gładź gipsowa ze szlifowaniem: " in t  # no context: no extra space or words


def test_extraction_keeps_a_clean_rate_context() -> None:
    from core.llm.extraction import ExtractionResult, ExtRateQuery, _rate_contexts

    def ctx(c: str | None) -> dict[str, str]:
        res = ExtractionResult(rate_queries=[ExtRateQuery(code="malowanie_2x", context=c)])
        return _rate_contexts(res)

    assert ctx("w pozostałej części mieszkania.") == {
        "malowanie_2x": "w pozostałej części mieszkania"
    }
    assert ctx("w 3 pokojach") == {} and ctx("u [NAME_1]") == {} and ctx(None) == {}


def test_pdf_variant_section_uses_short_names(s03: Fx) -> None:
    cat, spec, quote = s03
    v = quote.variants[0]
    doc = build_document(quote, spec, cat)
    assert doc.variants[0].text == (
        "Zalecamy wylewkę samopoziomującą (ujęta w sumie). Tańsza opcja: szlif i szpachlowanie, "
        "większe ryzyko odwzorowania nierówności na winylu. "
        f"Różnica: {money(v.saving)} zł, suma przy tańszej opcji: {money(v.cheaper_total)} zł."
    )


def test_scope_sentence_merges_related_work_for_case_a_shape(example_path: Path) -> None:
    from core.domain import Room, ScopeItem
    from core.render.scope import MAX_PHRASES, scope_phrases, scope_sentence

    cat = load_catalog(example_path)
    room = Room(name="łazienka", tiled_walls_m=(Decimal(2), Decimal(1)))
    codes = [
        "gruntowanie",
        "hydroizolacja",
        "plytki_podloga",
        "plytki_sciana",
        "szlif_45",
        "stelaz_wc",
        "zabudowa_plyty",
        "odplyw_liniowy",
        "spadki_prysznic",
        "montaz_kabiny",
        "bialy_montaz_lazienka",
        "punkt_wodkan",
        "lampa",
        "led_profil",
        "punkt_el_przerobka",
        "gladz",
        "malowanie_2x",
    ]
    spec = JobSpec(
        inquiry_id="a",
        rooms=(room,),
        scope=tuple(ScopeItem(code=c, qty=Decimal(2), tile_format="60x60") for c in codes),
    )
    quote = _pricing(spec, cat)
    assert len(scope_phrases(quote, spec, cat)) <= MAX_PHRASES
    got = scope_sentence(quote, spec, cat)
    assert "biały montaż łazienki z przeróbką punktu wod-kan" in got
    assert "montaż oświetlenia i przeróbki elektryczne (w tym profil LED)" in got
    assert got.count("LED") == 1 and got.count("stelaża") == 1


def test_edited_message_with_a_stale_amount_is_flagged(s02: Fx) -> None:
    from core.render.guard import foreign_amounts

    cat, spec, quote = s02
    gen = render_fixly(quote, spec, cat, CLIENT).text
    assert foreign_amounts(gen, quote, gen) == []
    old = f"{money(quote.total + Decimal(1650), cents=False)} zł"
    stale = gen.replace(f"{money(quote.total, cents=False)} zł", old)
    assert foreign_amounts(stale, quote, gen) == [old]
    # Counts next to no "zł" are free text, and any amount of the quote passes in either form.
    assert foreign_amounts(gen + " Start za 3 tygodnie.", quote, gen) == []
    line = next(x for x in quote.lines if x.kind.value == "item")
    assert foreign_amounts(f"Pozycja: {money(line.amount)} zł", quote, gen) == []


def test_job_label_uses_the_same_inference_as_the_message(s03: Fx) -> None:
    from core.domain.jobtype import LABEL, PHRASE, infer_job_type, job_label

    cat, spec, quote = s03
    assert infer_job_type(spec) == "mieszkanie" and job_label(spec) == "Mieszkanie"
    assert set(LABEL) == set(PHRASE)
    assert PHRASE["mieszkanie"] in render_fixly(quote, spec, cat, CLIENT).text


def test_pdf_has_no_zero_quantity_rows(s02: Fx) -> None:
    cat, spec, quote = s02
    first = next(ln for ln in quote.lines if ln.kind.name == "ITEM" and ln.included)
    ghost = first.model_copy(
        update={"code": "ghost", "name": "Pozycja zerowa", "qty": Decimal(0), "amount": Decimal(0)}
    )
    with_zero = quote.model_copy(update={"lines": [*quote.lines, ghost]})
    doc = build_document(with_zero, spec, cat, RenderConfig(), CLIENT, DocumentOptions())
    assert "Pozycja zerowa" not in [r.name for g in doc.groups for r in g.rows]


def test_job_type_from_bathroom_only_items_when_the_model_gave_no_rooms(s02: Fx) -> None:
    from core.domain.jobtype import infer_job_type

    _cat, spec, _quote = s02
    assert any(i.code == "odplyw_liniowy" for i in spec.scope)
    assert infer_job_type(spec.model_copy(update={"rooms": ()})) == "lazienka"
    # Without a bathroom-only item and without rooms nothing is guessed.
    floor_only = tuple(i for i in spec.scope if i.code in {"plytki_podloga", "gruntowanie"})
    assert infer_job_type(spec.model_copy(update={"rooms": (), "scope": floor_only})) == "inne"
