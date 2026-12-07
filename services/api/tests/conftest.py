from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TypeVar

import pytest
from core.catalog import Catalog, load_catalog
from core.evalkit import load_case, oracle_from_labels
from core.graph import DraftText, ProfileProposal
from core.llm import ExtractionResult, FakeProvider
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from pydantic import BaseModel

from glazurdar_api.app import create_app
from glazurdar_api.config import Settings

T = TypeVar("T", bound=BaseModel)
ROOT = Path(__file__).resolve().parents[3]
TOKEN = "test-token-0123456789"
DB_URL = os.environ.get("TEST_DATABASE_URL")  # set: the whole suite runs on Postgres
KEY = Fernet.generate_key().decode()
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


class SpyProvider(FakeProvider):
    """Records every text that would go to a model."""

    def __init__(self, extraction: ExtractionResult) -> None:
        super().__init__(
            by_schema={
                ExtractionResult: lambda _: extraction,
                ProfileProposal: lambda _: ProfileProposal(profile="standard", reason="test"),
                DraftText: lambda _: DraftText(intro="Dziękujemy.", closing="Prosimy o uwagi."),
            }
        )
        self.seen: list[str] = []

    def structured(self, system: str, user: str, schema: type[T]) -> T:
        self.seen.append(user)
        return super().structured(system, user, schema)


@pytest.fixture(scope="session")
def catalog() -> Catalog:
    return load_catalog(ROOT / "rates.example.yaml")  # synthetic rates only


@pytest.fixture
def s02_text() -> str:
    return str(load_case(ROOT / "eval" / "synthetic" / "S02.json", "synthetic").inquiry)


@pytest.fixture
def provider() -> SpyProvider:
    case = load_case(ROOT / "eval" / "synthetic" / "S02.json", "synthetic")
    return SpyProvider(oracle_from_labels(case))


@pytest.fixture
def data_dir(tmp_path: Path) -> Path:
    return tmp_path / "data"


def _reset_postgres() -> None:
    import psycopg

    with psycopg.connect(DB_URL or "", autocommit=True) as conn:
        conn.execute("drop schema public cascade")
        conn.execute("create schema public")


def _pg_dump(tables: tuple[str, ...]) -> bytes:
    import psycopg

    out = b""
    with psycopg.connect(DB_URL or "") as conn:
        for t in tables:
            exists = conn.execute("select to_regclass(%s)", (t,)).fetchone()
            if exists and exists[0]:
                out += repr(conn.execute(f"select * from {t}").fetchall()).encode()  # noqa: S608
    return out


@pytest.fixture
def graph_blob(data_dir: Path) -> Callable[[], bytes]:
    """Everything the graph stored, as bytes: the SQLite file or the Postgres checkpoint tables."""
    if DB_URL:
        tables = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")
        return lambda: _pg_dump(tables)
    return lambda: (data_dir / "graph.db").read_bytes()


@pytest.fixture
def orders_blob(data_dir: Path) -> Callable[[], bytes]:
    if DB_URL:
        return lambda: _pg_dump(("orders", "clients", "feedback"))
    return lambda: (data_dir / "orders.db").read_bytes()


@pytest.fixture
def client(catalog: Catalog, provider: SpyProvider, data_dir: Path) -> Iterator[TestClient]:
    if DB_URL:
        _reset_postgres()
    settings = Settings(
        api_token=TOKEN,
        data_dir=data_dir,
        rates_path=ROOT / "rates.example.yaml",
        client_data_key=KEY,
        eval_dir=data_dir / "eval",
        database_url=DB_URL,
    )
    app = create_app(settings, catalog, provider)
    with TestClient(app) as c:
        yield c
    app.state.service.close()
