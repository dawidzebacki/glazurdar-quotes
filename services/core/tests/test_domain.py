from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from core.domain import LineKind, Profile, Quote, QuoteLine, Unit

money = st.decimals(min_value=0, max_value=100000, places=2)


def _line(i: int, amount: Decimal, included: bool = True) -> QuoteLine:
    return QuoteLine(
        code=f"item_{i}",
        name="x",
        unit=Unit.M2,
        qty=Decimal(1),
        unit_rate=amount,
        amount=amount,
        conditional=not included,
        included=included,
    )


@given(st.lists(st.tuples(money, st.booleans()), max_size=30))
def test_quote_total_equals_sum_of_included_lines(rows: list[tuple[Decimal, bool]]) -> None:
    lines = tuple(_line(i, a, inc) for i, (a, inc) in enumerate(rows))
    total = sum((ln.amount for ln in lines if ln.included), Decimal(0))
    q = Quote(id="q", version=1, profile=Profile.STANDARD, lines=lines, total=total)
    assert q.total == sum((ln.amount for ln in q.lines if ln.included), Decimal(0))


@given(st.lists(money, min_size=1, max_size=30), st.decimals(min_value=1, max_value=500, places=2))
def test_quote_rejects_wrong_total(amounts: list[Decimal], drift: Decimal) -> None:
    lines = tuple(_line(i, a) for i, a in enumerate(amounts))
    wrong = sum(amounts, Decimal(0)) + drift
    with pytest.raises(ValidationError):
        Quote(id="q", version=1, profile=Profile.PREMIUM, lines=lines, total=wrong)


def test_negative_amount_only_for_discount_and_rounding() -> None:
    with pytest.raises(ValidationError):
        QuoteLine(code="x", name="x", amount=Decimal("-1"))
    QuoteLine(code="d", name="d", kind=LineKind.DISCOUNT, amount=Decimal("-100"))
    QuoteLine(code="r", name="r", kind=LineKind.ROUNDING, amount=Decimal("-12.50"))


def test_quote_version_starts_at_one() -> None:
    with pytest.raises(ValidationError):
        Quote(id="q", version=0, profile=Profile.STANDARD, lines=(), total=Decimal(0))


def test_models_are_frozen_and_strict() -> None:
    ln = _line(1, Decimal(10))
    with pytest.raises(ValidationError):
        ln.amount = Decimal(5)  # type: ignore[misc]
    with pytest.raises(ValidationError):
        QuoteLine.model_validate({"code": "a", "name": "a", "amount": 1, "bogus": 1})
