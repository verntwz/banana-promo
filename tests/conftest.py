import os
import sys
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Tests use their own data folder and a fixed end date, so results do not change by day.
TEST_END = date(2026, 6, 30)


@pytest.fixture(scope="session")
def data_dir(tmp_path_factory):
    from data.generate import generate

    out = tmp_path_factory.mktemp("banana_data")
    generate(end=TEST_END, seed=42, out_dir=out)
    os.environ["BANANA_DATA_DIR"] = str(out)
    os.environ["BANANA_CACHE_DIR"] = str(out / "cache")
    os.environ.setdefault("LLM_PROVIDER", "offline")
    os.environ.setdefault("EMBEDDING_BACKEND", "hashing")
    os.environ.setdefault("RERANKER", "none")
    return out


@pytest.fixture(scope="session")
def con(data_dir):
    import duckdb

    c = duckdb.connect(str(data_dir / "banana.duckdb"), read_only=True)
    yield c
    c.close()
