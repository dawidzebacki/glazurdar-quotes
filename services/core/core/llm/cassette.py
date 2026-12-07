"""Record model answers once, replay them in CI with no LLM call.

A cassette is a JSON file: {key: answer}. The key is sha256 of (schema name, system prompt,
user text), so a changed prompt or text is a miss, not a silent stale answer. Only redacted
text ever reaches a provider, so cassettes hold no client data. Real cases are never recorded
into the repo: `eval/cassettes/` is for synthetic cases only.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TypeVar

from pydantic import BaseModel

from core.llm.provider import LLMOutputError, LLMProvider, Usage
from core.privacy import assert_redacted

T = TypeVar("T", bound=BaseModel)


class CassetteMiss(KeyError):
    """No recorded answer for this prompt and text. Re-record by hand."""


def cassette_key(system: str, user: str, schema: type[BaseModel]) -> str:
    h = hashlib.sha256()
    for part in (schema.__name__, system, user):
        h.update(part.encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()


class RecordingProvider:
    """Wraps a real provider and saves every answer."""

    def __init__(self, inner: LLMProvider, path: Path) -> None:
        self._inner = inner
        self._path = path
        self.name = inner.name
        self.model = inner.model
        self._data: dict[str, object] = (
            json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        )

    @property
    def usage(self) -> Usage:
        return self._inner.usage

    @property
    def notes(self) -> list[str]:
        return list(getattr(self._inner, "notes", []))

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        key = cassette_key(system, user, schema)
        try:
            out = self._inner.structured(system, user, schema)
        except LLMOutputError as exc:  # a failed call is part of the recording too
            self._data[key] = {"_error": str(exc)}
            self._save()
            raise
        self._data[key] = out.model_dump(mode="json")
        self._save()
        return out

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(
            json.dumps(
                {"_model": self.model, **self._data}, ensure_ascii=False, indent=1, sort_keys=True
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )


class ReplayProvider:
    """Plays back a cassette. Never touches the network."""

    def __init__(self, path: Path) -> None:
        raw = json.loads(path.read_text(encoding="utf-8"))
        self.model = str(raw.pop("_model", "recorded"))
        self.name = f"replay:{self.model}"
        self._data = raw
        self.usage = Usage()
        self.notes: list[str] = [f"replayed from {path.name}, no model call"]

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        assert_redacted(user)
        self.usage.calls += 1
        key = cassette_key(system, user, schema)
        if key not in self._data:
            raise CassetteMiss(f"no recording for {schema.__name__} (prompt or text changed)")
        rec = self._data[key]
        if isinstance(rec, dict) and "_error" in rec:
            raise LLMOutputError(f"recorded failure: {rec['_error']}")
        return schema.model_validate(rec)
