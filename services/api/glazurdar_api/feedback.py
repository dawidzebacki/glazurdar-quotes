"""Feedback loop: what Dariusz changed between the draft and the approved quote.

Pure functions. The diff holds codes, catalog names and numbers, no client text, so it can sit in
the database and in private eval files. Hard rule 3 still applies: eval files live in eval/private.
"""

from __future__ import annotations

import difflib
from decimal import Decimal
from typing import Any

Json = dict[str, Any]


def _items(quote: Json) -> dict[str, Json]:
    out: dict[str, Json] = {}
    seen: dict[str, int] = {}
    for ln in quote["lines"]:
        if ln["kind"] != "item":
            continue
        n = seen.get(ln["code"], 0)
        seen[ln["code"]] = n + 1
        out[ln["code"] if n == 0 else f"{ln['code']}#{n + 1}"] = ln
    return out


def _brief(ln: Json) -> Json:
    return {
        "code": ln["code"],
        "name": ln["name"],
        "qty": ln["qty"],
        "unit": ln.get("unit"),
        "unit_rate": ln.get("unit_rate"),
        "amount": ln["amount"],
        "price_override": bool(ln.get("price_override")),
    }


def diff_quotes(draft: Json, approved: Json) -> Json:
    a, b = _items(draft), _items(approved)
    added = [_brief(b[k]) for k in b if k not in a]
    removed = [_brief(a[k]) for k in a if k not in b]
    changed: list[Json] = []
    conditional: list[Json] = []
    for k in a.keys() & b.keys():
        x, y = a[k], b[k]
        row: Json = {"code": y["code"], "name": y["name"]}
        if Decimal(x["qty"]) != Decimal(y["qty"]):
            row["qty"] = {"from": x["qty"], "to": y["qty"]}
        if x.get("unit_rate") != y.get("unit_rate"):
            row["unit_rate"] = {"from": x.get("unit_rate"), "to": y.get("unit_rate")}
            row["price_override"] = bool(y.get("price_override"))
        if len(row) > 2:
            changed.append(row)
        if x["included"] != y["included"]:
            conditional.append({"code": y["code"], "included": y["included"]})
    a_as = {x["code"] for x in draft["assumptions"]}
    b_as = {x["code"] for x in approved["assumptions"]}
    disc = next((ln for ln in approved["lines"] if ln["code"] == "rabat_negocjowany"), None)
    delta = Decimal(approved["total"]) - Decimal(draft["total"])
    return {
        "draft_version": draft["version"],
        "approved_version": approved["version"],
        "total": {"draft": draft["total"], "approved": approved["total"], "delta": str(delta)},
        "profile": (
            {"draft": draft["profile"], "approved": approved["profile"]}
            if draft["profile"] != approved["profile"]
            else None
        ),
        "lines_added": sorted(added, key=lambda r: r["code"]),
        "lines_removed": sorted(removed, key=lambda r: r["code"]),
        "lines_changed": sorted(changed, key=lambda r: r["code"]),
        "conditional_changed": sorted(conditional, key=lambda r: r["code"]),
        "assumptions_off": sorted(a_as - b_as),
        "assumptions_added": sorted(b_as - a_as),
        "negotiated_discount": disc["amount"] if disc else None,
    }


def message_edit(generated: str, final: str) -> Json:
    """Counts only: the text holds the client name, so it is not copied into the diff."""
    if generated == final:
        return {
            "edited": False,
            "lines_changed": 0,
            "chars_before": len(generated),
            "chars_after": len(final),
        }
    sm = difflib.SequenceMatcher(None, generated.splitlines(), final.splitlines())
    changed = sum(
        max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal"
    )
    return {
        "edited": True,
        "lines_changed": changed,
        "chars_before": len(generated),
        "chars_after": len(final),
    }


def approved_spec(values: Json) -> Json:
    """The spec as Dariusz approved it: dropped scope lines and switched-off assumptions removed."""
    spec: Json = dict(values["spec"])
    drop = set(values.get("dropped", []))
    off = set(values.get("dropped_assumptions", []))
    spec["scope"] = [i for i in spec["scope"] if i["code"] not in drop]
    spec["assumptions"] = [a for a in spec["assumptions"] if a["code"] not in off]
    return spec


def eval_case(
    order_id: str, values: Json, final: Json, feedback: Json, source: str, approved_at: str
) -> Json:
    """A private eval case: redacted inquiry as input, the approved job as labels."""
    return {
        "format": "approved_case.v1",
        "case_id": f"approved-{order_id}",
        "labels_status": "approved_by_dariusz",
        "approved_at": approved_at,
        "source": {"channel": source, "inquiry_text": values["redacted_text"]},
        "labels": {
            "jobspec": approved_spec(values),
            "profile": final["profile"],
            "quote_lines": [
                {
                    k: ln.get(k)
                    for k in (
                        "code",
                        "qty",
                        "unit",
                        "unit_rate",
                        "amount",
                        "conditional",
                        "included",
                    )
                }
                | {"price_override": bool(ln.get("price_override"))}
                for ln in final["lines"]
                if ln["kind"] == "item"
            ],
            "total": final["total"],
        },
        "feedback": feedback,
    }
