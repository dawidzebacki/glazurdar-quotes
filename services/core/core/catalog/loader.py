"""Load and validate a rates file. Fails loudly: a bad catalog must never reach pricing."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import yaml
from pydantic import ValidationError

from core.catalog.models import Catalog
from core.catalog.trips import parse_trips_rule

REQUIRED_PROFILES = frozenset({"standard", "premium"})


class CatalogError(ValueError):
    """The rates file is unreadable or breaks a catalog rule."""


def load_catalog(path: str | Path) -> Catalog:
    p = Path(path)
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise CatalogError(f"cannot read {p}: {exc}") from exc
    if not isinstance(raw, dict):
        raise CatalogError(f"{p}: top level must be a mapping")
    try:
        catalog = Catalog.model_validate(raw)
    except ValidationError as exc:
        raise CatalogError(f"{p}: schema error\n{exc}") from exc
    validate_catalog(catalog)
    return catalog


def validate_catalog(catalog: Catalog) -> None:
    """Cross-field rules that the schema cannot express."""
    errors: list[str] = []

    dupes = [c for c, n in Counter(i.code for i in catalog.items).items() if n > 1]
    if dupes:
        errors.append(f"duplicate item codes: {sorted(dupes)}")

    missing = REQUIRED_PROFILES - catalog.profiles.keys()
    if missing:
        errors.append(f"missing profiles: {sorted(missing)}")
    elif catalog.profiles["standard"].multiplier != 1:
        errors.append("profile standard must have multiplier 1")

    for name, mod in catalog.modifiers.items():
        unknown = set(mod.applies_to) - catalog.categories
        if unknown:
            errors.append(f"modifier {name}: unknown categories {sorted(unknown)}")

    tiers = [d.labour_above for d in catalog.discounts.volume]
    if tiers != sorted(tiers):
        errors.append("volume discounts must be sorted by labour_above ascending")

    try:
        parse_trips_rule(catalog.logistics.trips_rule)
    except ValueError as exc:
        errors.append(str(exc))

    if errors:
        raise CatalogError("invalid catalog:\n- " + "\n- ".join(errors))
