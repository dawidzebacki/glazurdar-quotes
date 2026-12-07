from core.llm.extraction import tile_signals_from_text


def test_long_tile_format_gives_signal() -> None:
    assert tile_signals_from_text("Płytki 60x120 na podłodze") == ["tiles:long_side_100"]
    assert tile_signals_from_text("gres 120×60 w łazience") == ["tiles:long_side_100"]


def test_other_numbers_give_no_signal() -> None:
    assert tile_signals_from_text("Płytki 60x60 na podłodze") == []
    assert tile_signals_from_text("łazienka 250x300, malowanie") == []
    assert tile_signals_from_text("łazienka 2x2 m") == []


def test_open_question_when_no_room_dimensions() -> None:
    from core.assumptions.engine import apply_rules
    from core.domain import JobSpec, ScopeItem

    spec = JobSpec(
        inquiry_id="t",
        signals=("building:developer_state",),
        scope=(ScopeItem(code="malowanie_2x", basis="walls_m2"),),
    )
    out = apply_rules(spec)
    assert any("Brak wymiarów" in q for q in out.open_questions)
