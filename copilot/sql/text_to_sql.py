"""Text-to-SQL on DuckDB.

1. Retrieve the 3 most relevant tables and the 3 most similar example questions (embeddings).
2. The LLM writes one DuckDB SELECT.
3. sqlglot checks it (SELECT only, known tables, LIMIT 1000).
4. Run it on a read-only connection. On error, give the error back to the LLM once.

With no LLM (offline), we adapt the closest example query to the products, channels and
promos named in the question.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import pandas as pd
import yaml

from app import config, llm
from app.metrics import METRIC_DEFINITIONS
from copilot import entities
from copilot.models import cosine_top_k, get_embedder
from copilot.sql.validate import SQLValidationError, validate_select
from data import world as W

LAYER_PATH = Path(__file__).resolve().parents[1] / "semantic_layer.yaml"
SQL_SCHEMA = {
    "type": "object",
    "properties": {"sql": {"type": "string"}, "explanation": {"type": "string"}},
    "required": ["sql", "explanation"],
    "additionalProperties": False,
}
SYSTEM = """You write DuckDB SQL for Banana's promo database. Banana is a fictional consumer electronics brand.
Rules:
- Write exactly one SELECT statement (CTEs are fine). Never change data.
- Use only the tables and columns you are given.
- "Today" is the last date in fact_daily_sales: use (SELECT MAX(date) FROM fact_daily_sales), never CURRENT_DATE.
- Match products by dim_product.name, channels by channel_id (OM = OrangeMart, KM = KiwiMall, BSO = Banana Store Online), vendors via dim_vendor.name.
- Round money to whole SGD. Give columns clear names.
Reply as JSON: {"sql": "...", "explanation": "one plain-English sentence"}."""


@dataclass
class SQLResult:
    question: str
    sql: str | None = None
    rows: pd.DataFrame | None = None
    error: str | None = None
    explanation: str = ""
    tables: list[str] = field(default_factory=list)
    examples: list[str] = field(default_factory=list)
    attempts: int = 0
    mode: str = "llm"


@lru_cache(maxsize=1)
def layer() -> dict:
    return yaml.safe_load(LAYER_PATH.read_text(encoding="utf-8"))


def known_tables() -> set[str]:
    return set(layer()["tables"])


def table_doc(name: str) -> str:
    t = layer()["tables"][name]
    cols = "\n".join(f"  - {c}: {d}" for c, d in t["columns"].items())
    return f"Table {name}: {t['description']}\n{cols}"


@lru_cache(maxsize=1)
def _index():
    emb = get_embedder()
    tables = list(layer()["tables"])
    tvec = emb.encode([table_doc(t) for t in tables])
    exs = layer()["examples"]
    evec = emb.encode([e["question"] for e in exs])
    return tables, tvec, exs, evec


def retrieve(question: str, k_tables: int = 3, k_examples: int = 3):
    tables, tvec, exs, evec = _index()
    q = get_embedder().encode([question])[0]
    top_t = [tables[i] for i, _ in cosine_top_k(q, tvec, k_tables)]
    # Make sure tables used by the best examples are present too.
    top_e = [(exs[i], s) for i, s in cosine_top_k(q, evec, k_examples)]
    for ex, _ in top_e[:1]:
        for t in known_tables():
            if re.search(rf"\b{t}\b", ex["sql"]) and t not in top_t:
                top_t.append(t)
    return top_t, top_e


def _prompt(
    question: str, tables: list[str], examples: list, error: str | None, previous: str | None
) -> str:
    metrics = "\n".join(f"- {k}: {v}" for k, v in layer()["metrics"].items())
    defs = "\n".join(f"- {k}: {v}" for k, v in METRIC_DEFINITIONS.items())
    ex = "\n\n".join(f"Q: {e['question']}\nSQL:\n{e['sql']}" for e, _ in examples)
    p = (
        f"Tables:\n{chr(10).join(table_doc(t) for t in tables)}\n\nMetric definitions:\n{metrics}\n{defs}\n\n"
        f"Examples:\n{ex}\n\nQuestion: {question}"
    )
    if error:
        p += f"\n\nYour previous SQL failed:\n{previous}\nError: {error}\nFix it."
    return p


def _run(sql: str) -> pd.DataFrame:
    con = config.connect(read_only=True)
    try:
        return con.execute(sql).df()
    finally:
        con.close()


def _offline_sql(question: str, examples: list) -> tuple[str | None, str]:
    """Adapt the closest example to the entities in the question."""
    ex, score = examples[0]
    if score < 0.35:
        return None, "No close example question, so I cannot write this query without an LLM."
    sql = ex["sql"]
    qe, ee = entities.find(question), entities.find(ex["question"])
    for old, new in zip(ee.products, qe.products, strict=False):
        sql = sql.replace(f"'{W.PRODUCT[old]['name']}'", f"'{W.PRODUCT[new]['name']}'")
    for old, new in zip(ee.channels, qe.channels, strict=False):
        sql = sql.replace(f"'{old}'", f"'{new}'")
    for old, new in zip(ee.promos, qe.promos, strict=False):
        sql = sql.replace(f"'{old}'", f"'{new}'")
    for old, new in zip(ee.events, qe.events, strict=False):
        sql = sql.replace(f"'{old}'", f"'{new}'")
    return sql, f"Adapted from the example: “{ex['question']}”"


def answer(question: str) -> SQLResult:
    tables, examples = retrieve(question)
    res = SQLResult(question, tables=tables, examples=[e["question"] for e, _ in examples])
    if not llm.available():
        res.mode = "offline"
        sql, res.explanation = _offline_sql(question, examples)
        if sql is None:
            res.error = res.explanation
            return res
        try:
            res.sql = validate_select(sql, known_tables())
            res.rows = _run(res.sql)
            res.attempts = 1
        except Exception as e:  # noqa: BLE001
            res.error = str(e)
        return res
    error = previous = None
    for attempt in range(2):  # first try + one self-correction
        res.attempts = attempt + 1
        try:
            out = llm.complete(
                _prompt(question, tables, examples, error, previous),
                SYSTEM,
                json_schema=SQL_SCHEMA,
                max_tokens=2000,
                purpose="text_to_sql",
            )
        except llm.LLMError as e:
            res.error = str(e)
            break
        previous = str(out.get("sql", ""))
        res.explanation = out.get("explanation", "")
        try:
            res.sql = validate_select(previous, known_tables())
            res.rows = _run(res.sql)
            res.error = None
            return res
        except (SQLValidationError, Exception) as e:  # noqa: BLE001
            error = str(e)
            res.error = error
    # Small local models sometimes fail twice. Try the closest example query as a last resort.
    sql, why = _offline_sql(question, examples)
    if sql is not None:
        try:
            res.sql = validate_select(sql, known_tables())
            res.rows = _run(res.sql)
            res.error, res.mode = None, "fallback"
            res.explanation = why
        except Exception:  # noqa: BLE001
            pass
    return res


def result_preview(df: pd.DataFrame | None, n: int = 20) -> str:
    if df is None:
        return "(no rows)"
    d = df.head(n).copy()
    for c in d.columns:
        if pd.api.types.is_datetime64_any_dtype(d[c]):
            d[c] = d[c].dt.date
    return d.to_csv(index=False)
