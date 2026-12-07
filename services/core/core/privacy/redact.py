"""PII redaction before any LLM call (the rules rule 5). Pure Python, local.

Covers: e-mails, phones, NIP/PESEL/IBAN, postal codes, street addresses, and names.
Names are the hard part. Regex cannot find every name, so two aids are used:
  1. `known_names`: names taken from the form fields (Fixly gives them), matched with
     Polish inflection (Kowalski, Kowalskiego, Kowalskim ...).
  2. Cue phrases ("nazywam się", "pozdrawiam", "imię i nazwisko") followed by capitalised words.
A name outside both aids is NOT caught. The mapping stays local. Log redacted text only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_CAP = r"[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+(?:-[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+)?"

# Order matters: longer and more specific patterns first.
_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("IBAN", re.compile(r"\b(?:PL)?\s?\d{2}(?:\s?\d{4}){6}\b")),
    (
        "PHONE",
        re.compile(r"(?<![\d.,])(?:\+?48[\s-]?)?(?:\d{3}[\s-]\d{3}[\s-]\d{3}|\d{9})(?![\d])"),
    ),
    ("PHONE", re.compile(r"(?<![\d.,])\d{2}[\s-]\d{3}[\s-]\d{2}[\s-]\d{2}(?![\d])")),
    ("ID", re.compile(r"(?<![\d.,])\d{3}-\d{3}-\d{2}-\d{2}(?![\d])")),  # NIP
    ("ID", re.compile(r"(?<![\d.,])\d{11}(?![\d])")),  # PESEL
    ("POSTAL", re.compile(r"(?<!\d)\d{2}-\d{3}(?!\d)")),
    (
        "ADDRESS",
        re.compile(
            r"\b(?:ul\.|ulica|al\.|aleja|pl\.|plac|os\.|osiedle)\s+"
            rf"(?:{_CAP}|\d+\s?[A-Za-z]?)(?:\s+{_CAP}){{0,3}}"
            r"\s+\d+[A-Za-z]?(?:\s?(?:/|m\.?|lok\.?)\s?\d+[A-Za-z]?)?",
            re.IGNORECASE,
        ),
    ),
)

_NAME_CUES = re.compile(
    r"(?i:nazywam się|jestem|z poważaniem|pozdrawiam serdecznie|pozdrawiam|"
    r"imię i nazwisko|imię|nazwisko|zleceniodawca|klient|z góry dziękuję|dziękuję)"
    rf"\s*[:,]?\s*(?P<name>{_CAP}(?:\s+{_CAP})?)"
)


class PIILeakError(ValueError):
    """Text sent to an LLM still looks like it holds PII."""


@dataclass(frozen=True)
class Redacted:
    text: str
    mapping: dict[str, str] = field(default_factory=dict)  # token -> original, stays local


class _Tokens:
    def __init__(self) -> None:
        self._by_value: dict[tuple[str, str], str] = {}
        self._count: dict[str, int] = {}
        self.mapping: dict[str, str] = {}

    def token(self, kind: str, value: str) -> str:
        key = (kind, value.casefold())
        if key not in self._by_value:
            n = self._count.get(kind, 0) + 1
            self._count[kind] = n
            tok = f"[{kind}_{n}]"
            self._by_value[key] = tok
            self.mapping[tok] = value
        return self._by_value[key]


def _name_stem_pattern(name: str) -> re.Pattern[str] | None:
    parts = [p for p in re.split(r"\s+", name.strip()) if len(p) >= 3]
    if not parts:
        return None
    alts = []
    for p in parts:
        if len(p) <= 4:  # short names: the name plus at most a 2-letter ending
            alts.append(re.escape(p) + r"\w{0,2}")
        else:  # inflected forms share the stem. Stem >= 4 letters, so "Marek" never hits "marmur"
            alts.append(re.escape(p[: max(4, len(p) - 2)]) + r"\w*")
    return re.compile(r"\b(?:" + "|".join(alts) + r")\b", re.IGNORECASE)


def redact(text: str, known_names: tuple[str, ...] = ()) -> Redacted:
    toks = _Tokens()
    out = text

    for name in known_names:
        pat = _name_stem_pattern(name)
        if pat:
            out = pat.sub(lambda m: toks.token("NAME", m.group(0)), out)

    for kind, pat in _PATTERNS:
        out = pat.sub(lambda m, k=kind: toks.token(k, m.group(0)), out)  # type: ignore[misc]

    def _cue(m: re.Match[str]) -> str:
        name = m.group("name")
        return m.group(0).replace(name, toks.token("NAME", name))

    out = _NAME_CUES.sub(_cue, out)
    return Redacted(text=out, mapping=toks.mapping)


def restore(text: str, mapping: dict[str, str]) -> str:
    for tok, original in mapping.items():
        text = text.replace(tok, original)
    return text


_LEAK_CHECKS = tuple(p for k, p in _PATTERNS if k in ("EMAIL", "PHONE", "ID", "POSTAL", "IBAN"))


def assert_redacted(text: str) -> None:
    """Defence in depth: refuse to send text that still matches a hard PII pattern."""
    for pat in _LEAK_CHECKS:
        if pat.search(text):
            raise PIILeakError("text still contains a PII pattern; redact before the LLM call")
