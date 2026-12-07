"""Order records and client data. SQLite for tests, Postgres in production (see db.py).

Client personal data lives in its own table. It is read only at render time and is never put
into the graph state, a prompt or a trace.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core.render import ClientInfo
from cryptography.fernet import Fernet

from glazurdar_api.db import Db, SqliteDb


def _schema(blob: str) -> list[str]:
    return [
        """create table if not exists orders (
            id text primary key,
            created_at text not null,
            source text not null,
            status text not null,
            greeting text,
            timeline text,
            show_why_us integer not null default 1,
            intro_text text,
            approved_at text
        )""",
        f"""create table if not exists clients (
            order_id text primary key references orders(id),
            original_text_enc {blob},
            message_enc {blob},
            first_name text,
            last_name text,
            city text,
            district text
        )""",
        """create table if not exists feedback (
            order_id text primary key references orders(id),
            created_at text not null,
            diff text not null
        )""",
    ]


@dataclass(frozen=True)
class OrderRow:
    id: str
    created_at: str
    source: str
    status: str
    greeting: str | None
    timeline: str | None
    show_why_us: bool
    intro_text: str | None


class OrderStore:
    def __init__(
        self, path: str | Path = ":memory:", key: str | None = None, db: Db | None = None
    ) -> None:
        self._fernet = Fernet((key or Fernet.generate_key().decode()).encode())
        self._db: Db = db or SqliteDb(path)
        self._db.script(_schema(self._db.blob_type))

    def create(
        self, order_id: str, source: str, client: ClientInfo, original_text: str = ""
    ) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        self._db.exec(
            "insert into orders (id, created_at, source, status) values (?, ?, ?, ?)",
            (order_id, now, source, "new"),
        )
        self._db.exec(
            "insert into clients "
            "(order_id, original_text_enc, first_name, last_name, city, district) "
            "values (?, ?, ?, ?, ?, ?)",
            (
                order_id,
                self._fernet.encrypt(original_text.encode()) if original_text else None,
                client.first_name,
                client.last_name,
                client.city,
                client.district,
            ),
        )

    def approved_at(self, order_id: str) -> str | None:
        r = self._db.one("select approved_at from orders where id = ?", (order_id,))
        return None if r is None else r["approved_at"]

    def get(self, order_id: str) -> OrderRow | None:
        r = self._db.one("select * from orders where id = ?", (order_id,))
        if r is None:
            return None
        return OrderRow(
            id=r["id"],
            created_at=r["created_at"],
            source=r["source"],
            status=r["status"],
            greeting=r["greeting"],
            timeline=r["timeline"],
            show_why_us=bool(r["show_why_us"]),
            intro_text=r["intro_text"],
        )

    def all(self) -> list[OrderRow]:
        ids = [r["id"] for r in self._db.all("select id from orders order by created_at desc")]
        return [row for i in ids if (row := self.get(i)) is not None]

    def client(self, order_id: str) -> ClientInfo:
        r = self._db.one("select * from clients where order_id = ?", (order_id,))
        if r is None:
            return ClientInfo()
        return ClientInfo(
            first_name=r["first_name"],
            last_name=r["last_name"],
            city=r["city"],
            district=r["district"],
        )

    def set_status(self, order_id: str, status: str) -> None:
        self._db.exec("update orders set status = ? where id = ?", (status, order_id))
        if status == "approved":
            now = datetime.now(UTC).isoformat(timespec="seconds")
            self._db.exec(
                "update orders set approved_at = ? where id = ? and approved_at is null",
                (now, order_id),
            )

    def original_text(self, order_id: str) -> str | None:
        r = self._db.one("select original_text_enc from clients where order_id = ?", (order_id,))
        if r is None or r["original_text_enc"] is None:
            return None
        return self._fernet.decrypt(bytes(r["original_text_enc"])).decode()

    def set_message(self, order_id: str, text: str | None) -> None:
        """Dariusz's edited message. It can hold the client name, so it is encrypted."""
        blob = self._fernet.encrypt(text.encode()) if text else None
        self._db.exec("update clients set message_enc = ? where order_id = ?", (blob, order_id))

    def message(self, order_id: str) -> str | None:
        r = self._db.one("select message_enc from clients where order_id = ?", (order_id,))
        if r is None or r["message_enc"] is None:
            return None
        return self._fernet.decrypt(bytes(r["message_enc"])).decode()

    def save_feedback(self, order_id: str, diff: dict[str, Any]) -> None:
        now = datetime.now(UTC).isoformat(timespec="seconds")
        self._db.exec(
            "insert into feedback (order_id, created_at, diff) values (?, ?, ?) "
            "on conflict (order_id) do update set created_at = excluded.created_at, "
            "diff = excluded.diff",
            (order_id, now, json.dumps(diff, ensure_ascii=False)),
        )

    def feedback(self, order_id: str) -> dict[str, Any] | None:
        r = self._db.one("select diff from feedback where order_id = ?", (order_id,))
        return None if r is None else dict(json.loads(r["diff"]))

    def purge_client_data(self, now: datetime | None = None, months: int = 24) -> int:
        """Retention: erase name, place, original text and edited message of orders approved over
        `months` ago. The approved quote (a redacted record) stays. Returns orders erased."""
        cutoff = ((now or datetime.now(UTC)) - timedelta(days=round(months * 30.4375))).isoformat(
            timespec="seconds"
        )
        return self._db.exec(
            "update clients set original_text_enc = null, message_enc = null, "
            "first_name = null, last_name = null, city = null, district = null "
            "where order_id in "
            "(select id from orders where approved_at is not null and approved_at < ?) "
            "and (original_text_enc is not null or message_enc is not null "
            "or first_name is not null or last_name is not null "
            "or city is not null or district is not null)",
            (cutoff,),
        )

    def update_document(
        self,
        order_id: str,
        *,
        greeting: str | None,
        timeline: str | None,
        show_why_us: bool,
        intro_text: str | None,
    ) -> None:
        self._db.exec(
            "update orders set greeting = ?, timeline = ?, show_why_us = ?, intro_text = ? "
            "where id = ?",
            (greeting, timeline, int(show_why_us), intro_text, order_id),
        )

    def ping(self) -> bool:
        return self._db.one("select 1 as ok") is not None

    def close(self) -> None:
        self._db.close()
