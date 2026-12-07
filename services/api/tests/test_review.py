"""Review edits, grouping, history, message edit, approval feedback."""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.catalog import Catalog
from fastapi.testclient import TestClient

from tests.conftest import HEADERS

CLIENT = {"first_name": "Anna", "city": "Gdańsk", "district": "Matarnia"}


def _create(client: TestClient, text: str) -> dict[str, Any]:
    r = client.post("/orders", headers=HEADERS, json={"text": text, "client": CLIENT})
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def _decide(client: TestClient, oid: str, **body: Any) -> dict[str, Any]:
    r = client.post(f"/orders/{oid}/decision", headers=HEADERS, json={"action": "edit", **body})
    assert r.status_code == 200, r.text
    out: dict[str, Any] = r.json()
    return out


def _sum(view: dict[str, Any]) -> Decimal:
    return sum((Decimal(x["amount"]) for x in view["quote"]["lines"] if x["included"]), Decimal(0))


def test_list_and_title_carry_client_columns(client: TestClient, s02_text: str) -> None:
    order = _create(client, s02_text)
    assert order["title"] == "Łazienka · Gdańsk Matarnia · Anna"
    row = client.get("/orders", headers=HEADERS).json()[0]
    assert (row["job_type"], row["client_first_name"], row["place"]) == (
        "Łazienka",
        "Anna",
        "Gdańsk Matarnia",
    )


def test_groups_follow_the_pdf_and_subtotals_add_up(client: TestClient, s02_text: str) -> None:
    v = _create(client, s02_text)
    assert [g["title"] for g in v["groups"]]
    for g in v["groups"]:
        assert Decimal(g["subtotal"]) == sum((Decimal(x["amount"]) for x in g["lines"]), Decimal(0))
    in_groups = sum((Decimal(g["subtotal"]) for g in v["groups"]), Decimal(0))
    extra = sum((Decimal(x["amount"]) for x in v["extra_lines"]), Decimal(0))
    assert in_groups + extra == Decimal(v["quote"]["total"])


def test_inline_edit_marks_price_override_and_shows_in_history(
    client: TestClient, s02_text: str
) -> None:
    v1 = _create(client, s02_text)
    line = v1["groups"][0]["lines"][0]
    v2 = _decide(
        client, v1["id"], line_edits=[{"code": line["code"], "qty": "3", "unit_rate": "999"}]
    )
    new = next(x for g in v2["groups"] for x in g["lines"] if x["code"] == line["code"])
    assert Decimal(new["qty"]) == 3 and Decimal(new["unit_rate"]) == 999
    assert new["price_override"] and new["catalog_rate"] == line["unit_rate"]
    assert Decimal(v2["quote"]["total"]) == _sum(v2)
    assert v2["previous_total"] == v1["quote"]["total"]
    assert [x["version"] for x in v2["versions"]] == [1, 2]
    assert any("cena ręczna" in s.lower() for s in v2["versions"][1]["summary"])
    # Validation: quantity must be above 0.
    r = client.post(
        f"/orders/{v1['id']}/decision",
        headers=HEADERS,
        json={"action": "edit", "line_edits": [{"code": line["code"], "qty": "0"}]},
    )
    assert r.status_code == 422


def test_add_catalog_item_and_custom_line(client: TestClient, s02_text: str) -> None:
    v1 = _create(client, s02_text)
    v2 = _decide(
        client,
        v1["id"],
        add_items=[{"code": "lampa", "qty": "2"}],
        custom_lines=[
            {"name": "Przesunięcie otworu", "unit": "szt", "qty": "1", "unit_rate": "500"}
        ],
    )
    codes = {x["code"] for g in v2["groups"] for x in g["lines"]}
    assert {"lampa", "wlasna_1"} <= codes
    assert Decimal(v2["quote"]["total"]) == _sum(v2)
    bad = client.post(
        f"/orders/{v1['id']}/decision",
        headers=HEADERS,
        json={"action": "edit", "add_items": [{"code": "nie_ma", "qty": "1"}]},
    )
    assert bad.status_code == 409


def test_message_edit_survives_a_new_version_and_stale_amounts_block(
    client: TestClient, s02_text: str
) -> None:
    v1 = _create(client, s02_text)
    oid = v1["id"]
    gen = client.get(f"/orders/{oid}/message", headers=HEADERS).json()
    assert gen["edited"] is False and gen["text"] == gen["generated"] and gen["blocked"] is False
    r = client.put(
        f"/orders/{oid}/message", headers=HEADERS, json={"text": gen["text"] + " Dopisek."}
    )
    assert r.json()["edited"] is True and r.json()["blocked"] is False
    assert client.get(f"/orders/{oid}/message.txt", headers=HEADERS).text.endswith("Dopisek.")
    # A new version changes the total: the edit stays, but the old amount in it is now wrong.
    line = v1["groups"][0]["lines"][0]
    v2 = _decide(client, oid, line_edits=[{"code": line["code"], "unit_rate": "999"}])
    assert v2["quote"]["total"] != v1["quote"]["total"]
    m = client.get(f"/orders/{oid}/message", headers=HEADERS).json()
    assert m["edited"] is True and m["blocked"] is True and m["amount_errors"]
    assert v2["message_blocked"] is True
    # Approval is refused while the amounts do not match.
    r = client.post(f"/orders/{oid}/decision", headers=HEADERS, json={"action": "approve"})
    assert r.status_code == 409 and "Kwoty w wiadomości" in r.json()["detail"]
    # The live check is what the panel calls while typing.
    chk = client.post(f"/orders/{oid}/message/check", headers=HEADERS, json={"text": m["text"]})
    assert chk.json()["blocked"] is True
    ok = client.post(f"/orders/{oid}/message/check", headers=HEADERS, json={"text": m["generated"]})
    assert ok.json() == {"amount_errors": [], "blocked": False}
    # Restoring the generated message unblocks it.
    r = client.put(f"/orders/{oid}/message", headers=HEADERS, json={"text": None})
    assert r.json()["blocked"] is False
    done = client.post(f"/orders/{oid}/decision", headers=HEADERS, json={"action": "approve"})
    assert done.status_code == 200 and done.json()["status"] == "approved"


def test_job_type_label_matches_the_message_inference(catalog: Catalog, data_dir: Path) -> None:
    from core.llm import ExtractionResult

    from glazurdar_api.app import create_app
    from glazurdar_api.config import Settings
    from tests.conftest import KEY, ROOT, TOKEN, SpyProvider

    rooms = [
        {"name": n, "floor_area_m2": a}
        for n, a in (
            ("salon", 21),
            ("sypialnia", 11),
            ("korytarz", 5.5),
            ("garderoba", 3),
            ("lazienka", 4.5),
        )
    ]
    ext = ExtractionResult.model_validate(
        {"rooms": rooms, "scope": [{"code": "stelaz_wc", "qty": 1}]}
    )
    prov = SpyProvider(ext)
    settings = Settings(
        api_token=TOKEN,
        data_dir=data_dir,
        rates_path=ROOT / "rates.example.yaml",
        client_data_key=KEY,
    )
    with TestClient(create_app(settings, catalog, prov)) as c:
        v = c.post(
            "/orders",
            headers=HEADERS,
            json={
                "text": "Wykończenie mieszkania: salon 21, sypialnia 11, korytarz 5.5, "
                "garderoba 3, łazienka 4.5 m2."
            },
        ).json()
    assert v["job_type"] == "Mieszkanie", (v["status"], v.get("extraction_issues"))


def test_approval_stores_feedback_and_a_private_eval_case(
    client: TestClient, s02_text: str, data_dir: Path
) -> None:
    v1 = _create(client, s02_text)
    oid = v1["id"]
    line = v1["groups"][0]["lines"][0]
    dropped = v1["groups"][0]["lines"][-1]["code"]
    assumption = (v1["quote"]["assumptions"] or [{"code": None}])[0]["code"]
    _decide(
        client,
        oid,
        drop_codes=[dropped],
        line_edits=[{"code": line["code"], "unit_rate": "999"}],
        add_items=[{"code": "lampa", "qty": "2"}],
        **({"dropped_assumptions": [assumption]} if assumption else {}),
    )
    gen = client.get(f"/orders/{oid}/message", headers=HEADERS).json()["text"]
    client.put(f"/orders/{oid}/message", headers=HEADERS, json={"text": gen + "\nDopisek."})
    done = client.post(
        f"/orders/{oid}/decision", headers=HEADERS, json={"action": "approve"}
    ).json()
    fbk = done["feedback"]
    assert done["status"] == "approved"
    assert [x["code"] for x in fbk["lines_removed"]] == [dropped]
    assert "lampa" in [x["code"] for x in fbk["lines_added"]]
    ch = next(x for x in fbk["lines_changed"] if x["code"] == line["code"])
    assert ch["unit_rate"]["to"].startswith("999") and ch["price_override"] is True
    assert fbk["message"]["edited"] is True and fbk["versions"] == 2
    assert Decimal(fbk["total"]["approved"]) - Decimal(fbk["total"]["draft"]) == Decimal(
        fbk["total"]["delta"]
    )
    if assumption:
        assert assumption in fbk["assumptions_off"]
    # The edited message survives approval and can be downloaded.
    assert client.get(f"/orders/{oid}/message.txt", headers=HEADERS).text.endswith("Dopisek.")
    # A private eval case: redacted text in, approved job as labels, no client name anywhere.
    case = json.loads((data_dir / "eval" / f"approved-{oid}.json").read_text(encoding="utf-8"))
    assert (
        case["format"] == "approved_case.v1" and case["labels"]["total"] == done["quote"]["total"]
    )
    blob = json.dumps(case, ensure_ascii=False) + json.dumps(fbk, ensure_ascii=False)
    assert "Anna" not in blob and "Dopisek" not in blob
    assert "lampa" in [i["code"] for i in case["labels"]["jobspec"]["scope"]]


def test_detect_client_is_local_and_returns_the_name(client: TestClient, s02_text: str) -> None:
    r = client.post("/detect-client", headers=HEADERS, json={"text": s02_text})
    assert r.json() == {"first_name": "Anna", "last_name": None}
    assert client.post("/detect-client", json={"text": s02_text}).status_code == 401


def test_pdf_inline_for_the_preview(client: TestClient, s02_text: str) -> None:
    from core.render.pdf import available_engine

    if available_engine() is None:
        return
    oid = _create(client, s02_text)["id"]
    r = client.get(f"/orders/{oid}/pdf?inline=true", headers=HEADERS)
    assert r.headers["content-disposition"].startswith("inline")
