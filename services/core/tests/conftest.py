from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="session")
def example_path() -> Path:
    return ROOT / "rates.example.yaml"


@pytest.fixture(scope="session")
def private_path() -> Path:
    return ROOT / "rates.private.yaml"
