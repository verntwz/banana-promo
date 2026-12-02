"""Check LLM-written SQL before it runs: one SELECT, known tables only, a row limit."""

from __future__ import annotations

import sqlglot
from sqlglot import exp

FORBIDDEN = (
    exp.Insert,
    exp.Update,
    exp.Delete,
    exp.Drop,
    exp.Create,
    exp.Alter,
    exp.Command,
    exp.Merge,
    exp.TruncateTable,
    exp.Copy,
    exp.Pragma,
    exp.Set,
    exp.Use,
    exp.Attach,
)
FORBIDDEN_FUNCS = ("read_", "glob", "httpfs", "sniff_csv", "query_table", "query", "getenv", "load")


class SQLValidationError(ValueError):
    pass


def validate_select(sql: str, known_tables: set[str], max_rows: int = 1000) -> str:
    """Return a safe SQL string, or raise SQLValidationError."""
    sql = sql.strip().rstrip(";")
    try:
        stmts = sqlglot.parse(sql, read="duckdb")
    except sqlglot.errors.ParseError as e:
        raise SQLValidationError(f"Could not parse SQL: {e}") from e
    stmts = [s for s in stmts if s is not None]
    if len(stmts) != 1:
        raise SQLValidationError("Write exactly one SQL statement.")
    tree = stmts[0]
    if not isinstance(tree, exp.Query):
        raise SQLValidationError("Only SELECT queries are allowed.")
    for node in tree.walk():
        if isinstance(node, FORBIDDEN):
            raise SQLValidationError(f"{type(node).__name__} is not allowed. Only SELECT.")
        if isinstance(node, exp.Func):
            name = (node.name if isinstance(node, exp.Anonymous) else node.sql_name()).lower()
            if any(name.startswith(f) for f in FORBIDDEN_FUNCS):
                raise SQLValidationError(f"Function {name} is not allowed.")
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if not name:
            raise SQLValidationError("Table functions are not allowed.")
        if name not in known_tables and name not in ctes:
            raise SQLValidationError(
                f"Unknown table '{t.name}'. Known tables: {', '.join(sorted(known_tables))}."
            )
        if t.args.get("db") or t.args.get("catalog"):
            raise SQLValidationError("Do not use schema or database prefixes.")
    if tree.args.get("limit") is None:
        tree = tree.limit(max_rows)
    else:
        lim = tree.args["limit"].expression
        if isinstance(lim, exp.Literal) and int(lim.this) > max_rows:
            tree = tree.limit(max_rows)
    return tree.sql(dialect="duckdb")
