#!/usr/bin/env python3
"""Reference price calculator for synthetic cases S01-S20 (DRAFT labels).

Rules (the plan section 4, rates.private.yaml):
- line = qty x unit_rate x modifier factors (x 1.15 when profile is premium)
- unit_rate = standard rate from the rates file, or price_pln (per unit) for custom_* lines
- modifiers: expected_modifiers[i] = {modifier, applies_to_line_ids}; factor read from the rates file
- labour = sum of lines; volume discount -5% when labour > 20000
- logistics = max(2, ceil(labour / 3000)) x 60, computed on labour BEFORE discount, one flat line
- total = labour - discount + logistics, rounded to 50 zl
- price_band_pln = [round(total * 0.9), round(total * 1.15)]  (draft band)

Usage: python3 price_reference.py [synthetic_dir] [rates_file]
Reads every S*.json, writes reference_price back into the file.
Defaults: cases in eval/synthetic/, rates in <repo root>/rates.private.yaml.
"""

import json
import math
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[2]
DEFAULT_RATES = REPO_ROOT / "rates.private.yaml"


def load_rates(path):
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    items = {i["code"]: i for i in data["items"]}
    return data, items


def price_case(case, rates, items):
    profile = case["signals"]["profile_expected"]
    pmult = rates["profiles"][profile]["multiplier"]
    mods = rates["modifiers"]
    factors = {}  # line id -> list of (modifier, factor)
    for m in case.get("expected_modifiers", []):
        if m["modifier"] in mods:
            for lid in m.get("applies_to_line_ids", []):
                factors.setdefault(lid, []).append((m["modifier"], mods[m["modifier"]]["factor"]))
    lines = []
    for l in case["expected_scope_codes"]:
        code = l["code"]
        if code.startswith("custom_"):
            rate = l["price_pln"]
        else:
            rate = items[code]["standard"]
        factor = 1.0
        for _, f in factors.get(l["id"], []):
            factor *= f
        value = l["qty"] * rate * factor * pmult
        lines.append(
            {
                "id": l["id"],
                "code": code,
                "qty": l["qty"],
                "unit_rate": rate,
                "modifier_factor": round(factor, 4),
                "profile_multiplier": pmult,
                "value": round(value, 2),
            }
        )
    labour = round(sum(x["value"] for x in lines), 2)
    discount = 0.0
    if labour > 20000:
        discount = round(labour * 0.05, 2)
    trips = max(2, math.ceil(labour / 3000))
    logistics = trips * 60
    raw = labour - discount + logistics
    total = int(round(raw / 50.0) * 50)
    by_id = {x["id"]: x for x in lines}
    # Optional lines are priced for information only. They never enter the total.
    optional = []
    for o in case.get("expected_optional_lines", []):
        rate = o["price_pln"] if o["code"].startswith("custom_") else items[o["code"]]["standard"]
        optional.append(
            {
                "code": o["code"],
                "qty": o["qty"],
                "unit_rate": rate,
                "value": round(o["qty"] * rate * pmult, 2),
                "in_total": False,
            }
        )
    # Variants: the recommended line is in the total. The cheaper one is shown as a delta.
    variants = []
    for v in case.get("expected_variants", []):
        line = by_id.get(v["line_id"])
        if line is None:
            continue
        cheaper_rate = items[v["cheaper"]]["standard"]
        cheaper_value = round(line["qty"] * cheaper_rate * pmult, 2)
        variants.append(
            {
                "line_id": v["line_id"],
                "recommended": v["recommended"],
                "cheaper": v["cheaper"],
                "recommended_value": line["value"],
                "cheaper_value": cheaper_value,
                "saving": round(line["value"] - cheaper_value, 2),
                "in_total": "recommended",
            }
        )
    return {
        "profile": profile,
        "lines": lines,
        "labour": labour,
        "discount": discount,
        "trips": trips,
        "logistics": logistics,
        "total_unrounded": round(raw, 2),
        "total": total,
        "price_band_pln": [int(round(total * 0.9)), int(round(total * 1.15))],
        "optional_lines": optional,
        "variants": variants,
        "note": "Draft. Logistics computed on labour before volume discount. "
        "Optional lines and variants are not in the total.",
    }


def main():
    d = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent
    rpath = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_RATES
    rates, items = load_rates(rpath)
    for f in sorted(d.glob("S[0-9][0-9].json")):
        case = json.loads(f.read_text(encoding="utf-8"))
        case["reference_price"] = price_case(case, rates, items)
        f.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        rp = case["reference_price"]
        print(
            f"{case['case_id']}  {rp['profile']:8s} labour={rp['labour']:>9.2f} disc={rp['discount']:>7.2f} "
            f"log={rp['logistics']:>4} total={rp['total']}"
        )


if __name__ == "__main__":
    main()
