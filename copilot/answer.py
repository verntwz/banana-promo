"""Promo Copilot: rewrite -> route -> tools -> answer with sources.

    sql   -> Text-to-SQL on DuckDB
    graph -> graph query (DuckDB tables or Neo4j)
    rag   -> hybrid retrieval over the documents
    multi -> agent loop over the tools above (max 4 steps), with a GraphRAG step

The answer writer uses only tool results, cites every source, and says "I do not know"
when the results do not answer the question.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import pandas as pd

from app import llm
from copilot import entities, router
from copilot.graph import query as graph_query
from copilot.graph.base import GraphResult, get_backend
from copilot.rag import retrieve
from copilot.sql import text_to_sql
from copilot.sql.text_to_sql import SQLResult, result_preview

MAX_STEPS = 4
IDK = "I do not know. The data and documents I can see do not answer this question."

ANSWER_SYSTEM = """You are Banana's Promo Copilot. Banana is a fictional electronics brand. You answer business
managers in plain, short English.
Rules:
- Use only the tool results below. Do not use outside knowledge.
- Cite each fact with its source tag in square brackets, for example [SQL], [Graph] or [D2].
- If the results do not answer the question, reply exactly: "I do not know." and say what is missing in one sentence.
- Lead with the answer in one or two sentences. Then give up to 5 short bullets if useful.
- Write money as SGD 12,345. Write discounts as percentages."""

AGENT_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["sql", "graph", "rag", "graphrag", "finish"]},
        "input": {"type": "string"},
        "reason": {"type": "string"},
    },
    "required": ["action", "input", "reason"],
    "additionalProperties": False,
}
AGENT_SYSTEM = """You plan tool calls to answer a question about Banana's promos. Tools:
- sql: a question for Text-to-SQL over sales and promo tables (numbers, lists).
- graph: a question about relationships (substitutes, accessories, vendors and channels, documents that mention things).
- rag: a search over documents (vendor agreements, pricing policy, campaign reviews).
- graphrag: find the entities in a text, walk 1-2 hops in the graph, and read the linked documents.
- finish: you have enough to answer (input is empty).
Call one tool per step. Use at most 4 steps. Reply as JSON."""


@dataclass
class Step:
    tool: str
    input: str
    reason: str = ""
    summary: str = ""


@dataclass
class CopilotAnswer:
    question: str
    rewritten: str
    route: str
    route_reason: str
    answer: str = ""
    sql: list[SQLResult] = field(default_factory=list)
    graph: list[GraphResult] = field(default_factory=list)
    chunks: list[retrieve.Hit] = field(default_factory=list)
    graph_facts: list[str] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    mode: str = "llm"

    def sources(self) -> list[dict]:
        out = []
        for i, s in enumerate(self.sql, start=1):
            tag = "SQL" if len(self.sql) == 1 else f"SQL{i}"
            out.append(
                {
                    "tag": tag,
                    "type": "sql",
                    "label": "Sales and promo tables",
                    "detail": s.sql or s.error,
                }
            )
        for i, g in enumerate(self.graph, start=1):
            tag = "Graph" if len(self.graph) == 1 else f"Graph{i}"
            out.append({"tag": tag, "type": "graph", "label": "Knowledge graph", "detail": g.query})
        for i, h in enumerate(self.chunks, start=1):
            out.append(
                {
                    "tag": f"D{i}",
                    "type": "doc",
                    "label": f"{h.doc_id} · {h.title}",
                    "detail": h.section,
                    "access_level": h.meta.get("access_level"),
                }
            )
        return out


# --------------------------------------------------------------------------- tools
def run_sql(ans: CopilotAnswer, q: str) -> str:
    r = text_to_sql.answer(q)
    ans.sql.append(r)
    return f"{0 if r.rows is None else len(r.rows)} rows" if not r.error else f"error: {r.error}"


def run_graph(ans: CopilotAnswer, q: str) -> str:
    r = graph_query.answer(q)
    ans.graph.append(r)
    return f"{0 if r.rows is None else len(r.rows)} rows" if not r.error else f"error: {r.error}"


def run_rag(ans: CopilotAnswer, q: str, role: str) -> str:
    hits = retrieve.search(q, role)
    have = {h.chunk_id for h in ans.chunks}
    ans.chunks.extend(h for h in hits if h.chunk_id not in have)
    return f"{len(hits)} passages"


def run_graphrag(ans: CopilotAnswer, q: str, role: str, hops: int = 2) -> str:
    """Entities in the question -> 1-2 hops in the graph -> facts + documents linked by MENTIONS."""
    e = entities.find(q)
    ids = e.node_ids()
    if not ids:
        return "no entities found"
    b = get_backend()
    nodes, links = b.subgraph(ids, hops=hops, limit=40, per_node=6)
    name = {n["id"]: n.get("name", n["id"]) for n in nodes}
    facts = []
    for lk in links:
        if lk["rel"] == "MENTIONS":
            continue
        extra = {k: v for k, v in lk.items() if k in ("share", "strength", "attach_rate")}
        facts.append(
            f"{name.get(lk['source'], lk['source'])} -{lk['rel']}-> {name.get(lk['target'], lk['target'])}"
            + (f" {extra}" if extra else "")
        )
    ans.graph_facts.extend(f for f in facts[:30] if f not in ans.graph_facts)
    docs = [
        lk["source"].split(":", 1)[1]
        for lk in links
        if lk["rel"] == "MENTIONS" and lk["target"] in ids
    ]
    docs = list(dict.fromkeys(docs))[:4]
    have = {h.chunk_id for h in ans.chunks}
    added = 0
    for d in docs:
        for h in retrieve.search(f"{q} {d}", role, k=8):
            if h.doc_id == d and h.chunk_id not in have:
                ans.chunks.append(h)
                have.add(h.chunk_id)
                added += 1
                break
    if ans.graph == [] and nodes:
        g = GraphResult(
            query=f"GraphRAG walk: {hops} hops from {', '.join(ids)}",
            language="walk",
            mode="graphrag",
        )
        g.nodes, g.links = nodes, links
        ans.graph.append(g)
    return f"{len(facts)} graph facts, {added} linked document passages"


# --------------------------------------------------------------------------- answer writing
def _context(ans: CopilotAnswer) -> str:
    parts = []
    for s in ans.sources():
        if s["type"] == "sql":
            r = ans.sql[int(s["tag"][3:] or 1) - 1]
            parts.append(
                f"[{s['tag']}] SQL: {r.sql}\nRows:\n{result_preview(r.rows)}"
                if not r.error
                else f"[{s['tag']}] SQL failed: {r.error}"
            )
        elif s["type"] == "graph":
            g = ans.graph[int(s["tag"][5:] or 1) - 1]
            rows = result_preview(g.rows) if g.rows is not None else "(walk)"
            parts.append(f"[{s['tag']}] Query: {g.query}\nRows:\n{rows}")
    if ans.graph_facts:
        parts.append("[Graph] Facts from the graph walk:\n" + "\n".join(ans.graph_facts))
    for i, h in enumerate(ans.chunks, start=1):
        parts.append(
            f"[D{i}] {h.doc_id} ({h.meta.get('doc_type')}, {h.meta.get('date')}):\n{h.text}"
        )
    return "\n\n".join(parts) if parts else "(no results)"


def _keywords(q: str) -> set[str]:
    stop = {
        "the",
        "a",
        "an",
        "of",
        "on",
        "in",
        "for",
        "to",
        "is",
        "are",
        "was",
        "were",
        "what",
        "which",
        "how",
        "did",
        "do",
        "does",
        "we",
        "our",
        "and",
        "or",
        "with",
        "by",
        "if",
        "it",
        "this",
        "that",
        "why",
        "when",
        "banana",
        "about",
        "any",
        "there",
        "be",
        "from",
        "at",
        "as",
        "they",
        "their",
    }
    words = {w for w in re.findall(r"[a-z0-9.&+-]+", q.lower()) if w not in stop and len(w) > 1}
    return {w[:-1] if w.endswith("s") and len(w) > 3 else w for w in words}  # crude plural folding


def _offline_answer(ans: CopilotAnswer) -> str:
    """Template answer from the tool results (used with no LLM). Extractive, so it stays faithful."""
    lines = []
    for i, r in enumerate(ans.sql, start=1):
        tag = "SQL" if len(ans.sql) == 1 else f"SQL{i}"
        if r.error or r.rows is None:
            continue
        if r.rows.empty:
            lines.append(f"The query returned no rows [{tag}].")
        elif r.rows.shape == (1, 1):
            v = r.rows.iloc[0, 0]
            lines.append(
                f"**{r.rows.columns[0].replace('_', ' ')}: {v:,.0f}** [{tag}]."
                if isinstance(v, (int, float))
                else f"**{v}** [{tag}]."
            )
        else:
            lines.append(f"I found {len(r.rows)} rows. The table below shows them [{tag}].")
    for i, g in enumerate(ans.graph, start=1):
        tag = "Graph" if len(ans.graph) == 1 else f"Graph{i}"
        if g.rows is None or g.error:
            continue
        if g.rows.empty:
            lines.append(f"The graph has no match for this [{tag}].")
            continue
        text_cols = [
            c
            for c in g.rows.columns
            if c not in ("node_id", "src", "dst", "rel_type", "label")
            and not pd.api.types.is_numeric_dtype(g.rows[c])
        ]
        name_col = next(
            (c for c in text_cols if c not in ("promo_id", "doc_id", "channel_id", "sku")), None
        ) or (text_cols[0] if text_cols else g.rows.columns[0])
        names = list(dict.fromkeys(g.rows[name_col].astype(str)))[:12]
        lines.append(f"From the knowledge graph: {', '.join(names)} [{tag}].")
    if ans.graph_facts and not any("[Graph" in x for x in lines):
        lines.append("Connected facts: " + "; ".join(ans.graph_facts[:5]) + " [Graph].")
    if ans.chunks:
        kw = _keywords(ans.rewritten)
        scored = []
        for i, h in enumerate(ans.chunks[:5], start=1):
            body = h.text.split("\n", 2)[-1]
            for sent in re.split(r"(?<=[.!?])\s+|\n- |\n", body):
                s = sent.strip(" -#")
                if s.startswith("|") and not set(s) <= set("|- "):
                    s = " · ".join(x.strip() for x in s.strip("|").split("|"))  # table row
                elif len(s) < 25:
                    continue
                overlap = len(kw & _keywords(s))
                scored.append((overlap - 0.1 * i, s, i, overlap))
        best = [x for x in sorted(scored, key=lambda x: -x[0]) if x[3] >= 1][:3]
        for _, s, i, _o in best:
            lines.append(f"- {s} [D{i}]")
    if not lines:
        return IDK
    return "\n".join(lines)


def write_answer(ans: CopilotAnswer) -> str:
    if not llm.available():
        return _offline_answer(ans)
    # Local models often run with a small context window, so cap the tool results.
    limit = int(os.environ.get("LLM_MAX_CONTEXT_CHARS", "12000"))
    prompt = f"Question: {ans.rewritten}\n\nTool results:\n{_context(ans)[:limit]}"
    try:
        return llm.complete(prompt, ANSWER_SYSTEM, max_tokens=1500, purpose="answer").strip()
    except llm.LLMError as e:
        return (
            f"{_offline_answer(ans)}\n\n_(The LLM call failed: {e}. This answer uses templates.)_"
        )


# --------------------------------------------------------------------------- multi
def run_multi(ans: CopilotAnswer, role: str) -> None:
    q = ans.rewritten
    if not llm.available():
        # Fixed plan: GraphRAG, then documents, then numbers if the question asks for them.
        for tool, fn in [
            ("graphrag", lambda: run_graphrag(ans, q, role)),
            ("rag", lambda: run_rag(ans, q, role)),
        ]:
            ans.steps.append(Step(tool, q, "fixed offline plan", fn()))
        if router._hits(router.SQL_CUES, q.lower()):
            ans.steps.append(Step("sql", q, "the question asks for numbers", run_sql(ans, q)))
        return
    for _ in range(MAX_STEPS):
        done = (
            "\n".join(
                f"{i}. {s.tool}({s.input!r}) -> {s.summary}" for i, s in enumerate(ans.steps, 1)
            )
            or "(none)"
        )
        try:
            plan = llm.complete(
                f"Question: {q}\n\nSteps so far:\n{done}\n\nResults so far:\n{_context(ans)[:6000]}",
                AGENT_SYSTEM,
                json_schema=AGENT_SCHEMA,
                max_tokens=600,
                purpose="agent_step",
            )
        except llm.LLMError:
            break
        tool = plan.get("action") if isinstance(plan, dict) else None
        if tool == "finish" or tool not in ("sql", "graph", "rag", "graphrag"):
            break  # done, or the model replied with something we cannot use
        if any(s.tool == tool and s.input == (plan.get("input") or q) for s in ans.steps):
            break  # the model is repeating itself
        inp = str(plan.get("input") or q)
        fn = {
            "sql": lambda i: run_sql(ans, i),
            "graph": lambda i: run_graph(ans, i),
            "rag": lambda i: run_rag(ans, i, role),
            "graphrag": lambda i: run_graphrag(ans, i, role),
        }[tool]
        ans.steps.append(Step(tool, inp, plan.get("reason", ""), fn(inp)))
    if not ans.steps:
        ans.steps.append(Step("graphrag", q, "fallback", run_graphrag(ans, q, role)))
        ans.steps.append(Step("rag", q, "fallback", run_rag(ans, q, role)))


def ask(
    question: str,
    history: list[dict] | None = None,
    role: str = "analyst",
    force_route: str | None = None,
) -> CopilotAnswer:
    history = history or []
    rewritten = router.rewrite(question, history)
    route, reason = (force_route, "chosen by the user") if force_route else router.route(rewritten)
    ans = CopilotAnswer(
        question, rewritten, route, reason, mode="llm" if llm.available() else "offline"
    )
    if route == "sql":
        ans.steps.append(Step("sql", rewritten, reason, run_sql(ans, rewritten)))
    elif route == "graph":
        ans.steps.append(Step("graph", rewritten, reason, run_graph(ans, rewritten)))
    elif route == "rag":
        ans.steps.append(Step("rag", rewritten, reason, run_rag(ans, rewritten, role)))
    else:
        run_multi(ans, role)
    ans.answer = write_answer(ans)
    return ans
