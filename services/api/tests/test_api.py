"""End to end on synthetic case S02, no UI: inquiry in, reviewed quote, message and PDF out."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal
from typing import Any

import pytest
from core.render.pdf import available_engine
from fastapi.testclient import TestClient

from tests.conftest import HEADERS, KEY, SpyProvider

CLIENT = {"first_name": "Anna", "city": "Gdańsk", "district": "Matarnia"}


def _create(client: TestClient, text: str) -> dict[str, Any]:
    r = client.post(
        "/orders", headers=HEADERS, json={"text": text, "source": "fixly", "client": CLIENT}
    )
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def test_health_is_open_and_the_rest_needs_the_token(client: TestClient, s02_text: str) -> None:
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/orders").status_code == 401
    bad = {"Authorization": "Bearer wrong-token-0123456789"}
    assert client.post("/orders", headers=bad, json={"text": s02_text}).status_code == 401


def test_s02_from_inquiry_to_approved_quote(client: TestClient, s02_text: str) -> None:
    order = _create(client, s02_text)
    assert order["status"] == "awaiting_review" and order["version"] == 1
    quote = order["quote"]
    shown = sum((Decimal(x["amount"]) for x in quote["lines"] if x["included"]), Decimal(0))
    assert Decimal(quote["total"]) == shown == Decimal(order["total"])
    assert order["profile_proposal"]["profile"] == "standard"

    listed = client.get("/orders", headers=HEADERS).json()
    assert [o["id"] for o in listed] == [order["id"]] and listed[0]["total"] == order["total"]

    oid = order["id"]
    r = client.put(
        f"/orders/{oid}/document",
        headers=HEADERS,
        json={"timeline": "Start po akceptacji, około dwóch tygodni pracy."},
    )
    assert r.status_code == 200

    # An edit makes version 2, the total still equals the sum of its lines.
    drop = quote["lines"][0]["code"]
    r = client.post(
        f"/orders/{oid}/decision",
        headers=HEADERS,
        json={"action": "edit", "drop_codes": [drop]},
    )
    v2 = r.json()
    assert r.status_code == 200 and v2["version"] == 2 and v2["status"] == "awaiting_review"
    assert drop not in {x["code"] for x in v2["quote"]["lines"]}
    shown2 = sum((Decimal(x["amount"]) for x in v2["quote"]["lines"] if x["included"]), Decimal(0))
    assert Decimal(v2["quote"]["total"]) == shown2

    msg = client.get(f"/orders/{oid}/message", headers=HEADERS).json()
    assert msg["text"].startswith("Dzień dobry Pani Anno,")
    assert "w Gdańsku (Matarnia)" in msg["text"] and "Start po akceptacji" in msg["text"]
    assert f"{Decimal(v2['quote']['total']):,.0f}".replace(",", " ") in msg["text"]
    assert "premium" not in msg["text"].lower() and "standard" not in msg["text"].lower()

    r = client.post(f"/orders/{oid}/decision", headers=HEADERS, json={"action": "approve"})
    assert r.json()["status"] == "approved"
    again = client.post(f"/orders/{oid}/decision", headers=HEADERS, json={"action": "approve"})
    assert again.status_code == 409


def test_greeting_edit_is_stored_outside_the_graph(
    client: TestClient,
    s02_text: str,
    graph_blob: Callable[[], bytes],
    orders_blob: Callable[[], bytes],
) -> None:
    oid = _create(client, s02_text)["id"]
    r = client.post(
        f"/orders/{oid}/decision",
        headers=HEADERS,
        json={"action": "edit", "greeting": "Dzień dobry Pani Aniu,"},
    )
    assert (
        r.status_code == 200 and r.json()["document"]["greeting"] == "Dzień dobry Pani Aniu,"
    )
    assert (
        client.get(f"/orders/{oid}/message", headers=HEADERS)
        .json()["text"]
        .startswith("Dzień dobry Pani Aniu,")
    )
    assert b"Aniu" not in graph_blob()


def test_client_data_never_reaches_a_model_or_the_graph(
    client: TestClient,
    provider: SpyProvider,
    s02_text: str,
    graph_blob: Callable[[], bytes],
    orders_blob: Callable[[], bytes],
) -> None:
    oid = _create(client, s02_text)["id"]
    client.get(f"/orders/{oid}/message", headers=HEADERS)
    assert provider.seen, "the fake model must have been called"
    for seen in provider.seen:
        assert "Anna" not in seen
    # The district line of the Fixly header stays in the redacted text (policy: names, phones,
    # e-mails and street addresses are redacted, the town and district are not).
    assert b"Anna" not in graph_blob()
    assert b"Anna" in orders_blob()  # it lives in the client table


def test_unknown_order_and_bad_resolution(client: TestClient, s02_text: str) -> None:
    assert client.get("/orders/nope", headers=HEADERS).status_code == 404
    oid = _create(client, s02_text)["id"]
    bad = {"action": "edit", "unmapped": [{"entry": "does not exist", "action": "reject"}]}
    r = client.post(f"/orders/{oid}/decision", headers=HEADERS, json=bad)
    assert r.status_code == 409
    assert client.get(f"/orders/{oid}", headers=HEADERS).json()["version"] == 1


def test_pdf_download(client: TestClient, s02_text: str) -> None:
    if available_engine() is None:
        pytest.skip("Chromium is not installed")
    oid = _create(client, s02_text)["id"]
    r = client.get(f"/orders/{oid}/pdf", headers=HEADERS)
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf"
    assert r.content.startswith(b"%PDF") and "oferta-" in r.headers["content-disposition"]


def test_original_text_is_encrypted_and_only_served_to_the_panel(
    client: TestClient,
    provider: SpyProvider,
    s02_text: str,
    graph_blob: Callable[[], bytes],
    orders_blob: Callable[[], bytes],
) -> None:
    oid = _create(client, s02_text)["id"]
    got = client.get(f"/orders/{oid}/original", headers=HEADERS).json()["text"]
    assert got == s02_text
    assert client.get(f"/orders/{oid}/original").status_code == 401
    # Not readable in the database file, not in the graph, never sent to a model.
    assert b"wycen" not in orders_blob()
    graph = graph_blob()
    assert s02_text.encode() not in graph and b"Anna" not in graph
    assert all(s02_text not in seen and "Anna" not in seen for seen in provider.seen)
    assert "text" not in client.get(f"/orders/{oid}", headers=HEADERS).json()


def test_original_text_does_not_reach_the_logs(
    client: TestClient, s02_text: str, caplog: pytest.LogCaptureFixture
) -> None:
    import logging

    with caplog.at_level(logging.DEBUG):
        oid = _create(client, s02_text)["id"]
        client.get(f"/orders/{oid}/message", headers=HEADERS)
    assert "Anna" not in caplog.text and s02_text[:40] not in caplog.text


def test_settings_need_a_valid_client_data_key() -> None:
    from glazurdar_api.config import Settings

    base = {"API_TOKEN": "x" * 20, "DATA_DIR": "d", "RATES_PATH": "r"}
    with pytest.raises(RuntimeError, match="CLIENT_DATA_KEY must be set"):
        Settings.from_env(base)
    with pytest.raises(RuntimeError, match="not a valid"):
        Settings.from_env({**base, "CLIENT_DATA_KEY": "short"})
    with pytest.raises(RuntimeError, match="API_TOKEN"):
        Settings.from_env({**base, "API_TOKEN": "short", "CLIENT_DATA_KEY": KEY})
    assert Settings.from_env({**base, "CLIENT_DATA_KEY": KEY}).client_data_key == KEY


def test_retention_erases_client_data_after_24_months(client: TestClient, s02_text: str) -> None:
    from datetime import UTC, datetime, timedelta

    svc = client.app.state.service  # type: ignore[attr-defined]
    keep = _create(client, s02_text)["id"]  # never approved: not erased
    gone = _create(client, s02_text)["id"]
    client.post(f"/orders/{gone}/decision", headers=HEADERS, json={"action": "approve"})
    assert svc.store.purge_client_data(datetime.now(UTC) + timedelta(days=23 * 30)) == 0
    assert svc.store.purge_client_data(datetime.now(UTC) + timedelta(days=25 * 30)) == 1
    assert svc.store.original_text(gone) is None and svc.store.client(gone).first_name is None
    assert svc.store.original_text(keep) == s02_text
    assert client.get(f"/orders/{gone}", headers=HEADERS).json()["quote"]["total"]  # quote stays


def test_catalog_lists_codes_without_rates(client: TestClient) -> None:
    data = client.get("/catalog", headers=HEADERS).json()
    assert {"code": "gladz", "name": "Gładź gipsowa ze szlifowaniem", "unit": "m2"} in data["items"]
    assert "floor_m2" in data["bases"] and "standard" not in str(data)
