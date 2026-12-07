"""A tiny database adapter: SQLite for tests and local work, Postgres in production.

The store writes SQL with `?` placeholders and plain types that both engines accept. Only the
blob type name and the placeholder style differ, so they are handled here.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

Row = Mapping[str, Any]


class Db:
    blob_type = "blob"

    def exec(self, sql: str, params: Sequence[Any] = ()) -> int:
        raise NotImplementedError

    def one(self, sql: str, params: Sequence[Any] = ()) -> Row | None:
        raise NotImplementedError

    def all(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        raise NotImplementedError

    def script(self, statements: Sequence[str]) -> None:
        for s in statements:
            self.exec(s)

    def close(self) -> None:
        raise NotImplementedError


class SqliteDb(Db):
    def __init__(self, path: str | Path = ":memory:") -> None:
        self._c = sqlite3.connect(str(path), check_same_thread=False)
        self._c.row_factory = sqlite3.Row
        self._lock = threading.Lock()

    def exec(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self._lock, self._c:
            return self._c.execute(sql, tuple(params)).rowcount

    def one(self, sql: str, params: Sequence[Any] = ()) -> Row | None:
        with self._lock:
            r = self._c.execute(sql, tuple(params)).fetchone()
        return None if r is None else dict(r)

    def all(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        with self._lock:
            return [dict(r) for r in self._c.execute(sql, tuple(params)).fetchall()]

    def close(self) -> None:
        self._c.close()


class PgDb(Db):
    blob_type = "bytea"

    def __init__(self, url: str) -> None:
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        self._pool = ConnectionPool(
            url, min_size=1, max_size=4, kwargs={"row_factory": dict_row}, open=True
        )

    @staticmethod
    def _sql(sql: str) -> str:
        return sql.replace("?", "%s")

    def exec(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self._pool.connection() as conn:  # commits when the block ends
            return conn.execute(self._sql(sql), tuple(params)).rowcount

    def one(self, sql: str, params: Sequence[Any] = ()) -> Row | None:
        with self._pool.connection() as conn:
            r = conn.execute(self._sql(sql), tuple(params)).fetchone()
        return None if r is None else _plain(r)

    def all(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        with self._pool.connection() as conn:
            return [_plain(r) for r in conn.execute(self._sql(sql), tuple(params)).fetchall()]

    def close(self) -> None:
        self._pool.close()


def _plain(row: Any) -> Row:
    """psycopg hands back memoryview for bytea in some cases: normalise to bytes."""
    return {k: bytes(v) if isinstance(v, memoryview) else v for k, v in row.items()}


def open_db(database_url: str | None, sqlite_path: str | Path) -> Db:
    return PgDb(database_url) if database_url else SqliteDb(sqlite_path)


def pg_checkpointer(url: str) -> tuple[Any, Any]:
    """LangGraph checkpointer on Postgres. Returns (saver, pool); close the pool on shutdown."""
    from langgraph.checkpoint.postgres import PostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import ConnectionPool

    pool = ConnectionPool(
        url,
        min_size=1,
        max_size=4,
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
        open=True,
    )
    saver = PostgresSaver(pool)  # type: ignore[arg-type]
    saver.setup()
    return saver, pool
