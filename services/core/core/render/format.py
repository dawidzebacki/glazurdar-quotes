"""Polish number formatting for client-facing text. Pure."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal

NBSP = " "


def _group(int_part: str) -> str:
    out = int_part[::-1]
    return NBSP.join(out[i : i + 3] for i in range(0, len(out), 3))[::-1]


def money(x: Decimal, *, cents: bool = True) -> str:
    """9650 -> '9 650,00' (cents) or '9 650' (whole zloty, only when there are no grosze)."""
    d = x.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if d < 0 else ""
    whole, frac = f"{abs(d):.2f}".split(".")
    if not cents and frac == "00":
        return f"{sign}{_group(whole)}"
    return f"{sign}{_group(whole)},{frac}"


def qty(x: Decimal) -> str:
    """4.79 -> '4,79', 2.00 -> '2', 12.50 -> '12,5'."""
    s = f"{x.normalize():f}"
    if "e" in s.lower():
        s = f"{x:f}"
    return s.replace(".", ",")


_NUM = re.compile(r"\d+(?:[  ]\d{3})*(?:[.,]\d+)?")


def number_tokens(text: str) -> list[str]:
    """Every number in a text as bare digits: '9 650,00' -> '965000'."""
    text = re.sub(r"\bm2\b", "m²", text)  # the unit is not a number
    return [re.sub(r"\D", "", m.group(0)) for m in _NUM.finditer(text)]
