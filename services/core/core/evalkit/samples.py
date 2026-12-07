"""Build a priced quote from the labels of a synthetic case, to render sample documents.

Not extraction: it takes the expected lines as the spec, so the render is checked on its own.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.catalog.models import Catalog
from core.domain.models import (
    Assumption,
    Confidence,
    JobSpec,
    OptionalItem,
    Profile,
    Quote,
    Room,
    ScopeItem,
    Unit,
    Variant,
)
from core.pricing import CustomLine, price_job


def _d(x: Any) -> Decimal:
    return Decimal(str(x))


def spec_from_labels(raw: dict[str, Any]) -> tuple[JobSpec, list[CustomLine]]:
    flags: dict[str, list[str]] = {}
    for m in raw.get("expected_modifiers", []):
        for lid in m.get("applies_to_line_ids", []):
            flags.setdefault(lid, []).append(m["modifier"])
    rooms = tuple(
        Room(
            name=r["name"], floor_area_m2=_d(r["floor_area_m2"]) if r.get("floor_area_m2") else None
        )
        for r in raw.get("rooms", [])
    )
    scope: list[ScopeItem] = []
    custom: list[CustomLine] = []
    for line in raw["expected_scope_codes"]:
        code = line["code"]
        if code.startswith("custom_"):
            name = code.removeprefix("custom_").replace("_", " ").capitalize()
            custom.append(
                CustomLine(
                    name,
                    _d(line["qty"]),
                    _d(line["price_pln"]),
                    unit=Unit.KPL,
                    section="Płytki" if "silikon" in code else None,
                )
            )
            continue
        fmt = re.search(r"\d+x\d+", str(line.get("derivation", "")))
        scope.append(
            ScopeItem(
                code=code,
                qty=_d(line["qty"]),
                flags=tuple(flags.get(line["id"], ())),
                tile_format=fmt.group(0) if fmt and code.startswith("plytki_") else None,
            )
        )
    assumptions = tuple(
        Assumption(
            code=a["rule"],
            text=a["text_for_client"],
            reason=a.get("reason", ""),
            confidence=Confidence.MEDIUM,
        )
        for a in raw.get("expected_assumptions", [])
    )
    variants = tuple(
        Variant(recommended=v["recommended"], cheaper=v["cheaper"])
        for v in raw.get("expected_variants", [])
    )
    optional = tuple(
        OptionalItem(code=o["code"], qty=_d(o["qty"]), internal_note=o.get("note"))
        for o in raw.get("expected_optional_lines", [])
    )
    spec = JobSpec(
        inquiry_id=raw["case_id"],
        rooms=rooms,
        scope=tuple(scope),
        assumptions=assumptions,
        variants=variants,
        optional=optional,
    )
    return spec, custom


def quote_from_labels(path: Path, catalog: Catalog) -> tuple[JobSpec, Quote, dict[str, Any]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    spec, custom = spec_from_labels(raw)
    profile = Profile(raw.get("signals", {}).get("profile_expected", "standard"))
    quote = price_job(spec, catalog, profile, quote_id=raw["case_id"], custom_lines=custom)
    return spec, quote, raw
