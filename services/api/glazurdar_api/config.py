from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    api_token: str  # shared secret between the Next.js server and this API
    data_dir: Path
    rates_path: Path
    client_data_key: str  # Fernet key: encrypts the original inquiry text at rest
    database_url: str | None = None  # Postgres in production, SQLite files in data_dir otherwise
    eval_dir: Path | None = None  # private eval cases from approved quotes (gitignored path)

    @staticmethod
    def from_env(env: Mapping[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env
        token = e.get("API_TOKEN", "")
        if len(token) < 16:
            raise RuntimeError("API_TOKEN must be set to at least 16 characters")
        return Settings(
            api_token=token,
            data_dir=Path(e.get("DATA_DIR", "data/api")),
            rates_path=Path(e.get("RATES_PATH", "rates.private.yaml")),
            database_url=e.get("DATABASE_URL") or None,
            eval_dir=Path(e["EVAL_DIR"]) if e.get("EVAL_DIR") else None,
            client_data_key=_valid_key(e.get("CLIENT_DATA_KEY", "")),
        )


def _valid_key(key: str) -> str:
    from cryptography.fernet import Fernet

    if not key:
        raise RuntimeError("CLIENT_DATA_KEY must be set (generate one with Fernet.generate_key())")
    try:
        Fernet(key.encode())
    except ValueError as exc:
        raise RuntimeError("CLIENT_DATA_KEY is not a valid Fernet key") from exc
    return key
