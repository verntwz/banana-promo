"""Score the Promo Copilot on eval/questions.yaml.

Metrics:
- router accuracy: the chosen route equals the expected route
- SQL execution accuracy: the result set equals the gold SQL's result set
- graph accuracy: the node ids returned equal the gold query's node ids
- RAG recall@5: share of expected documents found in the top 5 passages
- answer match: the answer contains the expected words
- faithfulness: an LLM judge checks the answer uses only the retrieved sources (needs an LLM)

Variants: with and without reranking, and with each graph backend (Neo4j is skipped when
it is not running). Prints one table and saves CSVs in eval/results/.

Run: make eval   (or: uv run python -m eval.run_eval --variants base)
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import config, llm  # noqa: E402

QUESTIONS = ROOT / "eval" / "questions.yaml"
RESULTS = ROOT / "eval" / "results"
JUDGE_SCHEMA = {
    "type": "object",
    "properties": {"score": {"type": "number"}, "reason": {"type": "string"}},
    "required": ["score", "reason"],
    "additionalProperties": False,
}


# --------------------------------------------------------------------------- helpers
def _con():
    return config.connect(read_only=True)


def resolve(item: dict) -> dict:
    """Fill {placeholders} from params_sql, using the first row that has a review document."""
    if "params_sql" not in item:
        return dict(item)
    con = _con()
    rows = con.execute(item["params_sql"]).df()
    con.close()
    docs = config.docs_dir()
    for r in rows.to_dict("records"):
        if (docs / f"REV-{r['promo_id']}.md").exists():
            out = {}
            for k, v in item.items():
                if isinstance(v, str):
                    out[k] = v.format(**r)
                elif isinstance(v, list):
                    out[k] = [x.format(**r) if isinstance(x, str) else x for x in v]
                else:
                    out[k] = v
            return out
    raise RuntimeError(f"No matching promo with a review for: {item['q']}")


def load_questions() -> list[dict]:
    raw = yaml.safe_load(QUESTIONS.read_text(encoding="utf-8"))
    out = []
    for route, items in raw.items():
        for item in items:
            q = resolve(item)
            q["route"] = route
            out.append(q)
    return out


def _canon(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    if isinstance(v, (int, float, np.integer, np.floating)):
        return round(float(v), 1)
    if isinstance(v, pd.Timestamp):
        return str(v.date())
    return str(v).strip()


def same_result(gold: pd.DataFrame, got: pd.DataFrame | None) -> bool:
    """Every gold column has a column in `got` with the same values (row order ignored)."""
    if got is None or len(gold) != len(got):
        return False
    pool = {c: sorted(map(str, map(_canon, got[c]))) for c in got.columns}
    used = set()
    for c in gold.columns:
        want = sorted(map(str, map(_canon, gold[c])))
        match = next((k for k, v in pool.items() if k not in used and v == want), None)
        if match is None:
            return False
        used.add(match)
    return True


def judge_faithfulness(question: str, answer: str, context: str) -> float | None:
    if not llm.available():
        return None
    try:
        out = llm.complete(
            f"Question: {question}\n\nSources:\n{context[:8000]}\n\nAnswer:\n{answer}\n\n"
            "Score from 0 to 1: what share of the answer's claims are supported by the sources? "
            "An honest 'I do not know' scores 1.",
            "You are a strict fact checker. Reply as JSON.",
            json_schema=JUDGE_SCHEMA,
            max_tokens=500,
            purpose="judge",
        )
        return float(out["score"])
    except llm.LLMError:
        return None


# --------------------------------------------------------------------------- run
def run_variant(questions: list[dict], rerank: bool, backend: str) -> pd.DataFrame:
    os.environ["RERANKER"] = "auto" if rerank else "none"
    os.environ["GRAPH_BACKEND"] = backend
    from copilot.answer import _context, ask
    from copilot.graph.base import node_ids_in

    rows = []
    con = _con()
    for q in questions:
        t0 = time.time()
        role = q.get("role", "manager")
        try:
            a = ask(q["q"], role=role)
            err = None
        except Exception as e:  # noqa: BLE001
            a, err = None, str(e)
        r = {
            "question": q["q"],
            "expected_route": q["route"],
            "route": a.route if a else None,
            "router_ok": bool(a and a.route == q["route"]),
            "seconds": round(time.time() - t0, 2),
            "error": err,
        }
        if "gold_sql" in q:
            gold = con.execute(q["gold_sql"]).df()
            r["sql_ok"] = bool(a and any(same_result(gold, s.rows) for s in a.sql))
        if "gold_graph" in q:
            gold = set(con.execute(q["gold_graph"]).df()["node_id"])
            got = set()
            for g in a.graph if a else []:
                got |= set(node_ids_in(g.rows))
            r["graph_ok"] = gold == got
        if q.get("expected_docs"):
            docs = {h.doc_id for h in (a.chunks[:5] if a else [])}
            exp = set(q["expected_docs"])
            r["recall_at_5"] = len(exp & docs) / len(exp)
        if q.get("expected_answer"):
            text = (a.answer if a else "").lower()
            r["answer_ok"] = all(w.lower() in text for w in q["expected_answer"])
        if a and q["route"] in ("rag", "multi"):
            r["faithfulness"] = (
                judge_faithfulness(q["q"], a.answer, _context(a)) if llm.available() else None
            )
        rows.append(r)
    con.close()
    return pd.DataFrame(rows)


def summarise(df: pd.DataFrame, variant: str) -> dict:
    def mean(col, mask=None):
        s = df[col] if mask is None else df.loc[mask, col]
        s = s.dropna()
        return None if s.empty else float(s.astype(float).mean())

    return {
        "variant": variant,
        "router_accuracy": mean("router_ok"),
        "sql_execution_accuracy": mean("sql_ok", df["expected_route"] == "sql")
        if "sql_ok" in df
        else None,
        "graph_accuracy": mean("graph_ok") if "graph_ok" in df else None,
        "rag_recall_at_5": mean("recall_at_5", df["expected_route"] == "rag")
        if "recall_at_5" in df
        else None,
        "multi_recall_at_5": mean("recall_at_5", df["expected_route"] == "multi")
        if "recall_at_5" in df
        else None,
        "answer_match": mean("answer_ok") if "answer_ok" in df else None,
        "faithfulness": mean("faithfulness") if "faithfulness" in df else None,
        "questions": len(df),
    }


def neo4j_available() -> bool:
    try:
        from copilot.graph.neo4j_backend import Neo4jBackend

        b = Neo4jBackend()
        b.driver.verify_connectivity()
        return True
    except Exception:  # noqa: BLE001
        return False


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default="all", choices=["all", "base"])
    args = ap.parse_args()
    questions = load_questions()
    counts = pd.Series([q["route"] for q in questions]).value_counts().to_dict()
    from copilot.models import get_embedder
    from copilot.rag.retrieve import reranker_active

    print(
        f"{len(questions)} questions {counts} · LLM: {llm.describe()} · embeddings: {get_embedder().name}"
    )
    variants = [("rerank on", True, "duckdb")]
    if args.variants == "all":
        variants += [("rerank off", False, "duckdb"), ("neo4j, rerank on", True, "neo4j")]
    summaries, details = [], []
    for name, rerank, backend in variants:
        if backend == "neo4j" and not neo4j_available():
            print(f"- {name}: skipped (Neo4j is not running; start it with `make neo4j`).")
            continue
        os.environ["RERANKER"] = "auto" if rerank else "none"
        if rerank and not reranker_active():
            name += " (reranker unavailable)"
        df = run_variant(questions, rerank, backend)
        df.insert(0, "variant", name)
        details.append(df)
        summaries.append(summarise(df, name))
    table = pd.DataFrame(summaries).set_index("variant")
    pd.set_option("display.width", 160)
    print(
        "\n"
        + table.map(
            lambda v: (
                "n/a"
                if v is None or (isinstance(v, float) and np.isnan(v))
                else (f"{v:.0%}" if isinstance(v, float) else v)
            )
        ).to_string()
    )
    RESULTS.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    table.to_csv(RESULTS / f"scores_{stamp}.csv")
    pd.concat(details).to_csv(RESULTS / f"details_{stamp}.csv", index=False)
    table.to_csv(RESULTS / "scores_latest.csv")
    print(f"\nSaved eval/results/scores_{stamp}.csv and details_{stamp}.csv")
    if not llm.available():
        print(
            "Note: no LLM configured, so these are offline-mode scores (rules and templates). "
            "Set ANTHROPIC_API_KEY (or LLM_PROVIDER=ollama) to score the LLM pipeline."
        )


if __name__ == "__main__":
    main()
