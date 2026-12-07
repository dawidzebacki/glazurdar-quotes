from pathlib import Path

import pytest
import yaml

from core.catalog import CatalogError, load_catalog


def _mutated(example_path: Path, tmp_path: Path, mutate) -> Path:  # type: ignore[no-untyped-def]
    raw = yaml.safe_load(example_path.read_text(encoding="utf-8"))
    mutate(raw)
    out = tmp_path / "rates.yaml"
    out.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return out


def test_example_loads(example_path: Path) -> None:
    cat = load_catalog(example_path)
    assert cat.profiles["standard"].multiplier == 1
    assert cat.item("hydroizolacja").unit == "m2"
    assert {"tiles", "demolition"} <= cat.categories


def test_private_loads_if_present(private_path: Path) -> None:
    if not private_path.exists():
        pytest.skip("rates.private.yaml not present (local only)")
    assert len(load_catalog(private_path).items) > 40


def test_example_does_not_copy_private_rates(example_path: Path, private_path: Path) -> None:
    if not private_path.exists():
        pytest.skip("rates.private.yaml not present (local only)")
    real = {i.code: i.standard for i in load_catalog(private_path).items}
    for item in load_catalog(example_path).items:
        assert item.standard != real[item.code], item.code


def test_example_has_no_private_notes(example_path: Path) -> None:
    text = example_path.read_text(encoding="utf-8")
    assert "observed" not in text
    assert "market" not in text


def test_duplicate_code_rejected(example_path: Path, tmp_path: Path) -> None:
    p = _mutated(example_path, tmp_path, lambda r: r["items"].append(dict(r["items"][0])))
    with pytest.raises(CatalogError, match="duplicate"):
        load_catalog(p)


def test_unknown_unit_rejected(example_path: Path, tmp_path: Path) -> None:
    def m(r: dict) -> None:  # type: ignore[type-arg]
        r["items"][0]["unit"] = "kg"

    with pytest.raises(CatalogError, match="schema"):
        load_catalog(_mutated(example_path, tmp_path, m))


def test_non_positive_rate_rejected(example_path: Path, tmp_path: Path) -> None:
    def m(r: dict) -> None:  # type: ignore[type-arg]
        r["items"][0]["standard"] = 0

    with pytest.raises(CatalogError, match="schema"):
        load_catalog(_mutated(example_path, tmp_path, m))


def test_modifier_with_unknown_category_rejected(example_path: Path, tmp_path: Path) -> None:
    def m(r: dict) -> None:  # type: ignore[type-arg]
        r["modifiers"]["large_format"]["applies_to"] = ["nonexistent"]

    with pytest.raises(CatalogError, match="unknown categories"):
        load_catalog(_mutated(example_path, tmp_path, m))


def test_missing_premium_profile_rejected(example_path: Path, tmp_path: Path) -> None:
    def m(r: dict) -> None:  # type: ignore[type-arg]
        del r["profiles"]["premium"]

    with pytest.raises(CatalogError, match="missing profiles"):
        load_catalog(_mutated(example_path, tmp_path, m))


def test_standard_multiplier_must_be_one(example_path: Path, tmp_path: Path) -> None:
    def m(r: dict) -> None:  # type: ignore[type-arg]
        r["profiles"]["standard"]["multiplier"] = 1.2

    with pytest.raises(CatalogError, match="multiplier 1"):
        load_catalog(_mutated(example_path, tmp_path, m))


def test_unknown_field_rejected(example_path: Path, tmp_path: Path) -> None:
    def m(r: dict) -> None:  # type: ignore[type-arg]
        r["items"][0]["standrad"] = 5

    with pytest.raises(CatalogError, match="schema"):
        load_catalog(_mutated(example_path, tmp_path, m))


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(CatalogError, match="cannot read"):
        load_catalog(tmp_path / "nope.yaml")
