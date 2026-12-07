"""First person singular for the Fixly message. The PDF keeps the plural ("zakładamy")."""

from __future__ import annotations

import re

_SG: dict[str, str] = {
    "zakładamy": "zakładam",
    "gruntujemy": "gruntuję",
    "kładziemy": "kładę",
    "kujemy": "kuję",
    "rozliczamy": "rozliczam",
    "wyceniamy": "wyceniam",
    "liczymy": "liczę",
    "ujmujemy": "ujmuję",
    "montujemy": "montuję",
    "wykonujemy": "wykonuję",
    "uwzględniamy": "uwzględniam",
    "przyjmujemy": "przyjmuję",
    "szpachlujemy": "szpachluję",
    "malujemy": "maluję",
    "prosimy": "proszę",
    "poprawimy": "poprawię",
    "ustalimy": "ustalę",
    "szacujemy": "szacuję",
    "zabezpieczamy": "zabezpieczam",
}
_WORD = re.compile(r"\w+")
PLURAL_VERB = re.compile(r"\b\w{3,}(?:emy|amy|imy|ymy)\b", re.IGNORECASE)


def to_sg(text: str) -> str:
    def swap(m: re.Match[str]) -> str:
        w = m.group(0)
        sg = _SG.get(w.lower())
        if sg is None:
            return w
        return sg[:1].upper() + sg[1:] if w[:1].isupper() else sg

    return _WORD.sub(swap, text)
