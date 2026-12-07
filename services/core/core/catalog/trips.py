"""The trips rule in the rates file is a string. Only one form is accepted, no eval."""

from __future__ import annotations

import math
import re
from decimal import Decimal

_RULE = re.compile(r"^max\(\s*(\d+)\s*,\s*ceil\(\s*labour\s*/\s*(\d+)\s*\)\s*\)$")


def parse_trips_rule(rule: str) -> tuple[int, int]:
    """`max(2, ceil(labour / 3000))` -> (2, 3000)."""
    m = _RULE.match(rule.strip())
    if not m:
        raise ValueError(f"unsupported trips_rule: {rule!r}")
    floor, step = int(m.group(1)), int(m.group(2))
    if step <= 0:
        raise ValueError("trips_rule step must be positive")
    return floor, step


def estimate_trips(rule: str, labour: Decimal) -> int:
    floor, step = parse_trips_rule(rule)
    return max(floor, math.ceil(labour / step))
