"""Graph route: the LLM writes a query for the active backend; offline we pick a template."""

from __future__ import annotations

import re

from app import llm
from copilot import entities
from copilot.graph.base import (
    GRAPH_SCHEMA,
    GraphBackend,
    GraphResult,
    GraphValidationError,
    get_backend,
    node_ids_in,
)

QUERY_SCHEMA = {
    "type": "object",
    "properties": {"query": {"type": "string"}},
    "required": ["query"],
    "additionalProperties": False,
}


def offline_query(question: str, b: GraphBackend) -> str | None:
    q = question.lower()
    e = entities.find(question)
    if e.products and re.search(r"lose sales|substitut|cannibali|instead", q):
        return b.template("substitutes", sku=e.products[0])
    if e.products and re.search(r"accessor|halo|sell together|attach|sells? with", q):
        return b.template("halo", sku=e.products[0])
    if re.search(r"document|review|agreement|mention", q) and len(e.node_ids()) >= 1:
        ids = [i for i in e.node_ids() if not i.startswith(("event:", "category:"))] or e.node_ids()
        return b.template("docs_mentioning", node_ids=ids[:3])
    if e.events and re.search(r"fund", q):
        m = re.search(r"(\d+)\s*%", q)
        return b.template(
            "promos_event_funder", event=e.events[0], threshold=int(m.group(1)) / 100 if m else 0.5
        )
    if re.search(r"vendor|reseller|seller", q) and len(e.channels) >= 2:
        return b.template("vendors_on_channels", channels=e.channels)
    if e.vendors and re.search(r"channel|sell on|sells on|where", q):
        return b.template("vendor_channels", vendor=e.vendors[0])
    if e.categories and re.search(r"product", q) and not e.products:
        return b.template("category_products", category=e.categories[0])
    if e.products and re.search(r"promo", q):
        return b.template("promos_for_product", sku=e.products[0])
    ids = e.node_ids()
    if ids:
        m = re.search(r"(\d|two|three)\s*hops?", q)
        if m:
            hops = {"two": 2, "three": 3}.get(m.group(1), None) or int(m.group(1))
            return b.template("within_hops", node_id=ids[0], hops=min(hops, 3))
        return b.template("neighbors", node_ids=ids[:3])
    return None


def answer(question: str, backend: GraphBackend | None = None) -> GraphResult:
    b = backend or get_backend()
    res = GraphResult(query="", language=b.language)
    if not llm.available():
        res.mode = "offline"
        query = offline_query(question, b)
        if query is None:
            res.error = "I could not match this question to a graph pattern without an LLM."
            return res
        candidates = [query]
    else:
        ex = "\n\n".join(f"Q: {q}\n{b.language.upper()}:\n{s}" for q, s in b.examples())
        prompt = (
            f"{GRAPH_SCHEMA}\n\n{b.schema_text()}\n\nExamples:\n{ex}\n\nQuestion: {question}\n"
            f"Write one read-only {b.language.upper()} query. Paths at most 4 hops, at most 200 rows."
        )
        candidates = []
        try:
            out = llm.complete(
                prompt,
                f"You write {b.language.upper()} graph queries. Reply as JSON.",
                json_schema=QUERY_SCHEMA,
                max_tokens=1500,
                purpose="graph_query",
            )
            candidates.append(str(out["query"]))
        except (llm.LLMError, KeyError) as err:
            # Small local models sometimes fail. Fall back to a ready-made query pattern.
            fallback = offline_query(question, b)
            if fallback is None:
                res.error = str(err)
                return res
            candidates.append(fallback)
            res.mode = "fallback"
    error = None
    for attempt in range(2):
        query = candidates[-1]
        res.query = query
        try:
            safe = b.validate(query)
            res.query = safe
            res.rows = b.run(safe)
            res.error = None
            break
        except (GraphValidationError, Exception) as err:  # noqa: BLE001
            error = str(err)
            res.error = error
            if not llm.available() or attempt == 1:
                break
            try:
                out = llm.complete(
                    f"{GRAPH_SCHEMA}\n\nQuestion: {question}\nYour query:\n{query}\nError: {error}\nFix it.",
                    f"You write {b.language.upper()} graph queries. Reply as JSON.",
                    json_schema=QUERY_SCHEMA,
                    max_tokens=1500,
                    purpose="graph_query_fix",
                )
                candidates.append(str(out["query"]))
            except (llm.LLMError, KeyError):
                break
    if res.error and llm.available() and res.mode != "fallback":
        fallback = offline_query(question, b)
        if fallback is not None:
            try:
                res.query = b.validate(fallback)
                res.rows = b.run(res.query)
                res.error, res.mode = None, "fallback"
            except Exception:  # noqa: BLE001
                pass
    ids = node_ids_in(res.rows) or entities.find(question).node_ids()
    if ids:
        res.nodes, res.links = b.subgraph(
            ids[:20], hops=1 if len(ids) < 6 else 0, limit=30, per_node=5
        )
    return res
