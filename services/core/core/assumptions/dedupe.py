"""One assumption per topic. A rule beats extraction text, a specific rule beats a general one."""

from __future__ import annotations

import re
from collections.abc import Sequence

from core.domain.models import Assumption

# Rule codes that fire together and say the same thing. Earlier in a tuple wins.
TOPICS: tuple[tuple[str, ...], ...] = (("developer_plaster", "walls_untiled"),)
# A rule that is active suppresses these rules (they would contradict it).
EXCLUDES: dict[str, tuple[str, ...]] = {"developer_state": ("pipes_chasing",)}

_SIMILAR = 0.6


def _words(text: str) -> frozenset[str]:
    return frozenset(w[:5] for w in re.findall(r"\w+", text.lower()) if len(w) > 3)


def _similar(a: str, b: str) -> bool:
    wa, wb = _words(a), _words(b)
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= _SIMILAR


def dedupe_assumptions(
    items: Sequence[Assumption], rule_codes: frozenset[str] = frozenset()
) -> tuple[Assumption, ...]:
    """Drop topic duplicates, then near-duplicate texts (a rule's text wins over extraction)."""
    present = {a.code for a in items}
    drop: set[str] = set()
    for topic in TOPICS:
        winner = next((c for c in topic if c in present), None)
        drop |= {c for c in topic if c in present and c != winner}
    kept: list[Assumption] = []
    for a in sorted(items, key=lambda x: x.code not in rule_codes):  # rules first
        if a.code in drop or any(_similar(a.text, k.text) for k in kept):
            continue
        kept.append(a)
    order = {id(a): i for i, a in enumerate(items)}
    return tuple(sorted(kept, key=lambda a: order[id(a)]))


_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_OPTION_MARKERS = {"kuchnia_meble": "IKEA"}


def strip_option_sentences(
    items: Sequence[Assumption], option_codes: frozenset[str]
) -> tuple[Assumption, ...]:
    """Remove "out of scope" sentences about work that is now offered as an option."""
    markers = [m for c, m in _OPTION_MARKERS.items() if c in option_codes]
    out: list[Assumption] = []
    for a in items:
        parts = [p for p in _SENTENCE.split(a.text) if not any(m in p for m in markers)]
        if not parts:
            continue
        upd: dict[str, str] = {"text": " ".join(parts)}
        if a.text_fixly:
            sg = [p for p in _SENTENCE.split(a.text_fixly) if not any(m in p for m in markers)]
            upd["text_fixly"] = " ".join(sg)
        out.append(a.model_copy(update=upd))
    return tuple(out)
