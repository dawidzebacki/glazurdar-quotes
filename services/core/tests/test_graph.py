"""Quote flow: interrupt, edit loop, versions, persistence, prose guard."""

from decimal import Decimal as D
from pathlib import Path

import pytest

from core.catalog import load_catalog
from core.graph import DraftText, ProfileProposal, QuoteFlow, ReviewDecision, draft_text_violations
from core.graph.quote_flow import FALLBACK
from core.llm import ExtractionResult, FakeProvider
from core.privacy import NameSources

TEXT = "Łazienka 4,8 m2, stan deweloperski. Stelaż WC. Pozdrawiam, Paulina Kowalska"
EXTRACTION = ExtractionResult.model_validate(
    {
        "rooms": [{"name": "lazienka", "floor_area_m2": 4.8}],
        "scope": [
            {"code": "plytki_podloga", "basis": "floor_m2", "room": "lazienka"},
            {"code": "stelaz_wc", "qty": 1},
        ],
        "signals": ["building:developer_state"],
    }
)


def _provider(draft: DraftText | None = None, profile: str = "standard") -> FakeProvider:
    d = draft or DraftText(intro="Dziękujemy za zapytanie.", closing="Prosimy o uwagi.")
    return FakeProvider(
        by_schema={
            ExtractionResult: lambda _: EXTRACTION,
            ProfileProposal: lambda _: ProfileProposal(profile=profile, reason="x"),
            DraftText: lambda _: d,
        }
    )


def _flow(
    example_path: Path,
    db: str | Path = ":memory:",
    draft: DraftText | None = None,
    profile: str = "standard",
) -> QuoteFlow:
    return QuoteFlow(load_catalog(example_path), _provider(draft, profile), db)


def test_runs_to_interrupt_and_waits(example_path: Path) -> None:
    f = _flow(example_path)
    f.start("t1", TEXT, NameSources(fixly_header=("Paulina",)))
    p = f.pending("t1")
    assert p and p["version"] == 1 and p["quote"]["lines"]
    q = f.quote_of("t1")
    assert q.total == sum((ln.amount for ln in q.lines if ln.included), D(0))


def test_raw_text_never_reaches_state_or_model(example_path: Path) -> None:
    f = _flow(example_path)
    f.start("t2", TEXT, NameSources(fixly_header=("Paulina",)))
    blob = str(f.graph.get_state(f._cfg("t2")).values)
    assert "Paulina" not in blob and "Kowalska" not in blob


def test_edit_makes_new_version_and_keeps_total_equal_to_sum(example_path: Path) -> None:
    f = _flow(example_path)
    f.start("t3", TEXT)
    first = f.quote_of("t3").total
    f.resume(
        "t3",
        ReviewDecision(
            action="edit",
            drop_codes=["stelaz_wc"],
            custom_lines=[{"name": "Przesunięcie otworu", "qty": D(1), "unit_rate": D(500)}],
            negotiated_discount_pln=D(100),
            negotiated_note="uzgodnione",
            profile="premium",
        ),
    )
    q = f.quote_of("t3")
    assert q.version == 2 and q.profile.value == "premium"
    assert "stelaz_wc" not in {ln.code for ln in q.lines}
    assert any(ln.code == "wlasna_1" for ln in q.lines)
    assert q.total == sum((ln.amount for ln in q.lines if ln.included), D(0))
    assert q.total != first
    assert len(f.graph.get_state(f._cfg("t3")).values["versions"]) == 2
    assert f.pending("t3")  # waits for review again


def test_approve_ends_the_flow(example_path: Path) -> None:
    f = _flow(example_path)
    f.start("t4", TEXT)
    out = f.resume("t4", ReviewDecision(action="approve"))
    assert out["status"] == "approved" and f.pending("t4") is None


def test_state_survives_restart(example_path: Path, tmp_path: Path) -> None:
    db = tmp_path / "flow.sqlite"
    f1 = _flow(example_path, db)
    f1.start("t5", TEXT)
    f1.close()
    f2 = _flow(example_path, db)  # new process, same file
    assert f2.pending("t5")["version"] == 1
    f2.resume("t5", ReviewDecision(action="approve"))
    assert f2.graph.get_state(f2._cfg("t5")).values["status"] == "approved"


def test_extraction_failure_ends_without_quote(example_path: Path) -> None:
    bad = ExtractionResult.model_validate(
        {"rooms": [{"name": "l", "floor_area_m2": 99.5}], "scope": []}
    )
    f = QuoteFlow(load_catalog(example_path), FakeProvider(lambda _: bad))
    out = f.start("t6", TEXT)
    assert out["status"] == "extraction_failed" and "quote" not in out
    assert f.pending("t6") is None


@pytest.mark.parametrize(
    "intro", ["Wycena wyniesie 5000 zł.", "To profil premium.", "Standardowy profil klienta."]
)
def test_draft_prose_guard_falls_back(example_path: Path, intro: str) -> None:
    f = _flow(example_path, draft=DraftText(intro=intro, closing="Dziękujemy."))
    f.start("t7", TEXT)
    d = f.pending("t7")["draft"]
    assert d["intro"] == FALLBACK.intro
    assert f.graph.get_state(f._cfg("t7")).values["draft_fallback"] is True
    assert not draft_text_violations(FALLBACK)


def test_edited_draft_survives_reprice(example_path: Path) -> None:
    f = _flow(example_path)
    f.start("t8", TEXT)
    f.resume("t8", ReviewDecision(action="edit", intro="Dzień dobry, wycena poniżej."))
    assert f.pending("t8")["draft"]["intro"] == "Dzień dobry, wycena poniżej."


# --- unmapped items in review ---------------------------------------------------------------

from core.graph import UnmappedResolution  # noqa: E402

MESSY = ExtractionResult.model_validate(
    {
        "rooms": [{"name": "lazienka", "floor_area_m2": 4.8}],
        "scope": [
            {"code": "plytki_podloga", "basis": "floor_m2", "room": "lazienka"},
            {"code": "montaz_wc", "basis": "each"},  # invented code
            {"code": "lampa", "basis": "each", "flags": ["bogus"]},  # invented flag
        ],
        "unmapped": ["wymiana okien"],
    }
)


def _messy(example_path: Path) -> QuoteFlow:
    p = FakeProvider(
        by_schema={
            ExtractionResult: lambda _: MESSY,
            ProfileProposal: lambda _: ProfileProposal(),
            DraftText: lambda _: DraftText(intro="Dziękujemy.", closing="Prosimy o uwagi."),
        }
    )
    return QuoteFlow(load_catalog(example_path), p)


def test_unmapped_items_are_shown_in_the_review(example_path: Path) -> None:
    f = _messy(example_path)
    f.start("u1", TEXT)
    got = f.pending("u1")["unmapped_items"]
    assert "code:montaz_wc" in got and "flag:lampa:bogus" in got and "model:wymiana okien" in got


def test_assign_custom_reject_resolve_entries(example_path: Path) -> None:
    f = _messy(example_path)
    f.start("u2", TEXT)
    f.resume(
        "u2",
        ReviewDecision(
            action="edit",
            unmapped=[
                UnmappedResolution(
                    entry="code:montaz_wc", action="assign", code="stelaz_wc", qty=D(1)
                ),
                UnmappedResolution(
                    entry="model:wymiana okien",
                    action="custom",
                    name="Wymiana okna",
                    qty=D(1),
                    unit_rate=D(900),
                ),
                UnmappedResolution(entry="flag:lampa:bogus", action="reject"),
            ],
        ),
    )
    q = f.quote_of("u2")
    codes = {ln.code for ln in q.lines}
    assert "stelaz_wc" in codes and "wlasna_1" in codes
    assert q.total == sum((ln.amount for ln in q.lines if ln.included), D(0))
    assert not any(
        u in f.pending("u2")["unmapped_items"]
        for u in ("code:montaz_wc", "model:wymiana okien", "flag:lampa:bogus")
    )


def test_bad_resolution_changes_nothing(example_path: Path) -> None:
    f = _messy(example_path)
    f.start("u3", TEXT)
    before = f.quote_of("u3")
    for bad in (
        UnmappedResolution(entry="code:nie_ma", action="reject"),
        UnmappedResolution(entry="code:montaz_wc", action="assign", code="zmyslony", qty=D(1)),
        UnmappedResolution(entry="code:montaz_wc", action="assign", code="stelaz_wc"),
        UnmappedResolution(entry="code:montaz_wc", action="custom", name="x"),
    ):
        with pytest.raises(ValueError):
            f.resume("u3", ReviewDecision(action="edit", unmapped=[bad]))
    assert f.quote_of("u3") == before and f.pending("u3")


def _lines(f: QuoteFlow, tid: str) -> dict[str, "object"]:
    return {ln.code: ln for ln in f.quote_of(tid).lines}


def test_line_edit_changes_qty_and_rate_and_marks_override(example_path: Path) -> None:
    from core.graph import LineEditIn

    f = _flow(example_path)
    f.start("e1", TEXT)
    before = _lines(f, "e1")["stelaz_wc"]
    f.resume(
        "e1",
        ReviewDecision(
            action="edit", line_edits=[LineEditIn(code="stelaz_wc", qty=D(2), unit_rate=D(777))]
        ),
    )
    q = f.quote_of("e1")
    ln = next(x for x in q.lines if x.code == "stelaz_wc")
    assert ln.qty == D(2) and ln.unit_rate == D(777) and ln.amount == D(1554)
    assert ln.price_override and ln.qty_override and ln.catalog_rate == before.unit_rate  # type: ignore[attr-defined]
    assert q.total == sum((x.amount for x in q.lines if x.included), D(0))
    # Clearing the edit brings the computed numbers back.
    f.resume("e1", ReviewDecision(action="edit", line_edits=[LineEditIn(code="stelaz_wc")]))
    back = _lines(f, "e1")["stelaz_wc"]
    assert not back.price_override and back.unit_rate == before.unit_rate  # type: ignore[attr-defined]


def test_line_edit_validation() -> None:
    from pydantic import ValidationError

    from core.graph import LineEditIn

    for bad in ({"qty": D(0)}, {"qty": D(-1)}, {"unit_rate": D(-5)}):
        with pytest.raises(ValidationError):
            LineEditIn(code="x", **bad)


def test_add_catalog_item_and_custom_line_with_unit_then_remove(example_path: Path) -> None:
    from core.graph import AddItemIn
    from core.graph.quote_flow import CustomLineIn

    f = _flow(example_path)
    f.start("a1", TEXT)
    f.resume(
        "a1",
        ReviewDecision(
            action="edit",
            add_items=[AddItemIn(code="lampa", qty=D(3))],
            custom_lines=[
                CustomLineIn(name="Przesunięcie otworu", qty=D(1), unit_rate=D(500), unit="szt")
            ],
        ),
    )
    lines = _lines(f, "a1")
    assert lines["lampa"].qty == D(3) and "wlasna_1" in lines  # type: ignore[attr-defined]
    assert lines["wlasna_1"].unit is not None  # type: ignore[attr-defined]
    f.resume("a1", ReviewDecision(action="edit", drop_codes=["wlasna_1", "lampa"]))
    after = _lines(f, "a1")
    assert "wlasna_1" not in after and "lampa" not in after
    with pytest.raises(ValueError, match="unknown catalog code"):
        f.resume(
            "a1", ReviewDecision(action="edit", add_items=[AddItemIn(code="nie_ma", qty=D(1))])
        )


def test_switching_off_assumptions_removes_them_from_the_quote(example_path: Path) -> None:
    f = _flow(example_path)
    f.start("s1", TEXT)
    codes = [a.code for a in f.quote_of("s1").assumptions]
    assert codes
    f.resume("s1", ReviewDecision(action="edit", dropped_assumptions=codes[:1]))
    assert codes[0] not in [a.code for a in f.quote_of("s1").assumptions]
    f.resume("s1", ReviewDecision(action="edit", dropped_assumptions=[]))  # switched back on
    assert codes[0] in [a.code for a in f.quote_of("s1").assumptions]
