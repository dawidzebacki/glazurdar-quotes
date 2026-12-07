"""Where known client names come from. They feed `redact(known_names=...)`.

Three sources, in order of reliability:
  1. the Fixly header / form field (the name as the platform shows it, often "Marek P."),
  2. the sender name of the e-mail ("Marek Przykładowy <marek@example.com>"),
  3. the signature at the end of the message.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_CAP = r"[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+(?:-[A-ZĄĆĘŁŃÓŚŹŻ][a-ząćęłńóśźż]+)?"
_SENDER = re.compile(r'^\s*"?(?P<name>[^"<@]+?)"?\s*<[^>]+>\s*$')
_SIGNATURE = re.compile(
    r"(?is)(?:pozdrawiam(?: serdecznie)?|z poważaniem|z wyrazami szacunku|dziękuję)"
    rf"[\s,.!]*(?P<name>{_CAP}(?:\s+{_CAP})?)\s*$"
)


@dataclass(frozen=True)
class NameSources:
    fixly_header: tuple[str, ...] = ()
    email_sender: tuple[str, ...] = ()  # raw "From" headers or plain names
    signature: tuple[str, ...] = ()  # names already pulled out by hand, optional

    def all(self, body: str = "") -> tuple[str, ...]:
        names: list[str] = [n.strip() for n in self.fixly_header if n.strip()]
        for raw in self.email_sender:
            n = sender_name(raw)
            if n:
                names.append(n)
        names += [n.strip() for n in self.signature if n.strip()]
        sig = signature_name(body)
        if sig:
            names.append(sig)
        return tuple(dict.fromkeys(names))  # unique, order kept


def sender_name(header: str) -> str | None:
    """`Jan Kowalski <jan@example.com>` -> `Jan Kowalski`. A bare address gives None."""
    h = header.strip()
    if "@" in h and "<" not in h:
        return None
    m = _SENDER.match(h)
    name = m.group("name").strip() if m else h
    return name or None


def signature_name(body: str) -> str | None:
    """The name closing a message, after "Pozdrawiam" and similar."""
    m = _SIGNATURE.search(body.strip())
    return m.group("name") if m else None


_HEADER_NAME = re.compile(
    rf"(?im)^\s*(?:klient|imię|imie|zleceniodawca|od|nadawca)\s*:\s*(?P<name>{_CAP}(?:\s+(?:{_CAP}|[A-ZĄĆĘŁŃÓŚŹŻ]\.))?)\s*$"
)
_CLOSING = re.compile(
    r"(?i:pozdrawiam(?: serdecznie)?|z poważaniem|z wyrazami szacunku|dziękuję)[\s,.!]*"
    rf"(?P<name>{_CAP}(?:\s+(?:{_CAP}|[A-ZĄĆĘŁŃÓŚŹŻ]\.))?)\s*$",
    re.M,
)
_LAST_LINE = re.compile(rf"^(?P<name>{_CAP}(?:\s+(?:{_CAP}|[A-ZĄĆĘŁŃÓŚŹŻ]\.))?)[.!]?$")


def guess_client_name(text: str) -> tuple[str, str | None] | None:
    """Best local guess of the client name: header field, signature or a lone closing name.

    Runs on the raw text, on this machine only. Nothing here goes to a model. Returns
    (first_name, last_name or initial), or None when nothing looks like a name.
    """
    full: str | None = None
    m = _HEADER_NAME.search(text)
    if m:
        full = m.group("name")
    if full is None:
        full = signature_name(text)
    if full is None:  # a name after the closing phrase, with a phone or e-mail below it
        closing = _CLOSING.search(text)
        full = closing.group("name") if closing else None
    if full is None:
        lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
        if len(lines) > 1:
            last = _LAST_LINE.match(lines[-1])
            if last:
                full = last.group("name")
    if full is None:
        return None
    parts = full.split()
    return parts[0], (parts[1] if len(parts) > 1 else None)
