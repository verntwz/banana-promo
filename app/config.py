"""Paths and settings. Read env vars once, in one place."""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")


def data_dir() -> Path:
    return Path(os.environ.get("BANANA_DATA_DIR", ROOT / "data"))


def db_path() -> Path:
    return data_dir() / "banana.duckdb"


def truth_path() -> Path:
    return data_dir() / "ground_truth.json"


def docs_dir() -> Path:
    return data_dir() / "docs"


def cache_dir() -> Path:
    p = Path(os.environ.get("BANANA_CACHE_DIR", ROOT / ".cache"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def connect(read_only: bool = True):
    import duckdb

    return duckdb.connect(str(db_path()), read_only=read_only)
