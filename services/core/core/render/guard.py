"""Number guard for a message Dariusz edited by hand.

The generated message is guarded when it is built. A hand-edited one can drift: after a new quote
version it may still hold the old total. Every amount (a number followed by "zł") must be one the
current quote produced, or must stand in the freshly generated text. Pure.
"""

from __future__ import annotations

import re
from decimal import Decimal

from core.domain.models import Quote
from core.render.format import money, number_tokens

_AMOUNT = re.compile(r"(\d+(?:[   ]\d{3})*(?:[.,]\d+)?)\s*(?:zł|PLN|pln|złotych)(?![\wąćęłńóśźż])")


def _forms(x: Decimal) -> set[str]:
    return set(number_tokens(money(x))) | set(number_tokens(money(x, cents=False)))


def quote_amounts(quote: Quote) -> set[str]:
    """Every amount the quote itself produced, in the forms a message may use."""
    amounts: list[Decimal] = [quote.total]
    for ln in quote.lines:
        amounts.append(abs(ln.amount))
        if ln.unit_rate is not None:
            amounts.append(ln.unit_rate)
    for v in quote.variants:
        amounts += [v.cheaper_total, v.cheaper_amount, v.recommended_amount, v.saving]
    for o in quote.optional_lines:
        amounts += [o.amount, o.unit_rate]
        if o.amount_max is not None:
            amounts.append(o.amount_max)
    out: set[str] = set()
    for a in amounts:
        out |= _forms(a)
    return out


def foreign_amounts(text: str, quote: Quote, generated: str) -> list[str]:
    """Amounts in `text` that neither the quote nor the generated message holds."""
    allowed = quote_amounts(quote) | {
        t for m in _AMOUNT.finditer(generated) for t in number_tokens(m.group(1))
    }
    bad: list[str] = []
    for m in _AMOUNT.finditer(text):
        tokens = number_tokens(m.group(1))
        if tokens and tokens[0] not in allowed:
            bad.append(m.group(0).strip())
    return list(dict.fromkeys(bad))
