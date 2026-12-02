"""Default graph backend: two DuckDB tables, queried with SQL (recursive CTEs for paths).
NetworkX is used for shortest paths. Needs no extra service."""

from __future__ import annotations

import json
from functools import lru_cache

import networkx as nx
import pandas as pd
import sqlglot
from sqlglot import exp

from app import config
from copilot.graph.base import MAX_HOPS, MAX_RESULTS, GraphBackend, GraphValidationError
from copilot.sql.validate import SQLValidationError, validate_select

TABLES_DOC = """Storage: graph_nodes(node_id VARCHAR, label VARCHAR, props JSON) and
graph_edges(src VARCHAR, dst VARCHAR, rel_type VARCHAR, props JSON).
node_id looks like 'product:BBD', 'channel:OM', 'vendor:V1', 'promo:P012', 'event:11.11',
'category:Phone', 'doc:REV-P012', 'banana:BANANA'. Read properties with props->>'name'
(text) or CAST(props->>'share' AS DOUBLE) (numbers). Return node_id columns so the answer
can show the graph. Recursive CTEs must carry a depth column and stop at depth <= 4."""


PRIORITY = {
    "Product": 0,
    "Channel": 1,
    "Vendor": 2,
    "Category": 3,
    "Event": 4,
    "Banana": 5,
    "Promo": 6,
    "Document": 7,
}


def _q(s: str) -> str:
    return s.replace("'", "''")


class DuckDBGraphBackend(GraphBackend):
    name = "duckdb"
    language = "sql"

    def schema_text(self) -> str:
        return TABLES_DOC

    def template(self, intent: str, **kw) -> str:
        if intent == "substitutes":
            return (
                f"SELECT e.dst AS node_id, n.props->>'name' AS product, CAST(e.props->>'strength' AS DOUBLE) AS strength\n"
                f"FROM graph_edges e JOIN graph_nodes n ON n.node_id = e.dst\n"
                f"WHERE e.src = 'product:{_q(kw['sku'])}' AND e.rel_type = 'SUBSTITUTE_OF'"
            )
        if intent == "halo":
            return (
                f"SELECT e.dst AS node_id, n.props->>'name' AS accessory, CAST(e.props->>'attach_rate' AS DOUBLE) AS attach_rate\n"
                f"FROM graph_edges e JOIN graph_nodes n ON n.node_id = e.dst\n"
                f"WHERE e.src = 'product:{_q(kw['sku'])}' AND e.rel_type = 'HALO_TO' ORDER BY attach_rate DESC"
            )
        if intent == "vendors_on_channels":
            chans = ", ".join(f"'channel:{c}'" for c in kw["channels"])
            return (
                f"SELECT v.node_id, v.props->>'name' AS vendor\nFROM graph_nodes v JOIN graph_edges e ON e.src = v.node_id\n"
                f"WHERE v.label = 'Vendor' AND e.rel_type = 'SELLS_ON' AND e.dst IN ({chans})\n"
                f"GROUP BY v.node_id, vendor HAVING COUNT(DISTINCT e.dst) = {len(kw['channels'])}"
            )
        if intent == "promos_event_funder":
            return (
                f"SELECT p.node_id, p.props->>'promo_id' AS promo_id, p.props->>'sku' AS sku, p.props->>'channel_id' AS channel_id,\n"
                f"       CAST(f.props->>'share' AS DOUBLE) AS vendor_share\n"
                f"FROM graph_nodes p\nJOIN graph_edges d ON d.src = p.node_id AND d.rel_type = 'DURING' AND d.dst = 'event:{_q(kw['event'])}'\n"
                f"JOIN graph_edges f ON f.src = p.node_id AND f.rel_type = 'FUNDED_BY' AND f.dst LIKE 'vendor:%'\n"
                f"WHERE CAST(f.props->>'share' AS DOUBLE) > {float(kw.get('threshold', 0.5))} ORDER BY promo_id"
            )
        if intent == "docs_mentioning":
            ids = kw["node_ids"]
            inlist = ", ".join(f"'{_q(i)}'" for i in ids)
            return (
                f"SELECT d.node_id, d.props->>'doc_id' AS doc_id, d.props->>'name' AS title\n"
                f"FROM graph_nodes d JOIN graph_edges m ON m.src = d.node_id AND m.rel_type = 'MENTIONS'\n"
                f"WHERE m.dst IN ({inlist})\nGROUP BY d.node_id, doc_id, title HAVING COUNT(DISTINCT m.dst) = {len(ids)}\nORDER BY doc_id"
            )
        if intent == "promos_for_product":
            return (
                f"SELECT p.node_id, p.props->>'promo_id' AS promo_id, p.props->>'channel_id' AS channel_id,\n"
                f"       p.props->>'start_date' AS start_date, CAST(p.props->>'discount_pct' AS DOUBLE) AS discount_pct\n"
                f"FROM graph_edges e JOIN graph_nodes p ON p.node_id = e.src\n"
                f"WHERE e.rel_type = 'APPLIES_TO' AND e.dst = 'product:{_q(kw['sku'])}' ORDER BY start_date"
            )
        if intent == "vendor_channels":
            return (
                f"SELECT c.node_id, c.props->>'name' AS channel FROM graph_edges e JOIN graph_nodes c ON c.node_id = e.dst\n"
                f"WHERE e.src = 'vendor:{_q(kw['vendor'])}' AND e.rel_type = 'SELLS_ON'"
            )
        if intent == "category_products":
            return (
                f"SELECT p.node_id, p.props->>'name' AS product FROM graph_edges e JOIN graph_nodes p ON p.node_id = e.src\n"
                f"WHERE e.rel_type = 'IN_CATEGORY' AND e.dst = 'category:{_q(kw['category'])}'"
            )
        if intent == "within_hops":
            return (
                f"WITH RECURSIVE walk(node_id, depth) AS (\n  SELECT '{_q(kw['node_id'])}', 0\n  UNION\n"
                f"  SELECT CASE WHEN e.src = w.node_id THEN e.dst ELSE e.src END, w.depth + 1\n"
                f"  FROM walk w JOIN graph_edges e ON w.node_id IN (e.src, e.dst)\n  WHERE w.depth < {int(kw.get('hops', 2))}\n)\n"
                f"SELECT DISTINCT n.node_id, n.label, n.props->>'name' AS name, MIN(w.depth) AS hops\n"
                f"FROM walk w JOIN graph_nodes n USING (node_id) WHERE w.depth > 0 GROUP BY ALL ORDER BY hops, n.label"
            )
        if intent == "neighbors":
            inlist = ", ".join(f"'{_q(i)}'" for i in kw["node_ids"])
            return (
                f"SELECT e.src, e.rel_type, e.dst, s.props->>'name' AS src_name, d.props->>'name' AS dst_name\n"
                f"FROM graph_edges e JOIN graph_nodes s ON s.node_id = e.src JOIN graph_nodes d ON d.node_id = e.dst\n"
                f"WHERE e.src IN ({inlist}) OR e.dst IN ({inlist})"
            )
        raise KeyError(intent)

    def examples(self) -> list[tuple[str, str]]:
        t = self.template
        return [
            (
                "Which products may lose sales if we discount the BananaPhone 8 Lite?",
                t("substitutes", sku="BP-8L"),
            ),
            ("Which accessories sell together with the BananaBook 13?", t("halo", sku="BBK-13")),
            (
                "Which vendors sell on both OrangeMart and KiwiMall?",
                t("vendors_on_channels", channels=["OM", "KM"]),
            ),
            (
                "Which promos during 11.11 were funded more than 50% by vendors?",
                t("promos_event_funder", event="11.11", threshold=0.5),
            ),
            (
                "Which documents mention Yellow Tech Retail and the BananaPad Air?",
                t("docs_mentioning", node_ids=["vendor:V2", "product:BPD-A"]),
            ),
            ("Which promos ran on the BananaWatch 5?", t("promos_for_product", sku="BW-5")),
            ("On which channels does Ripe Gadgets sell?", t("vendor_channels", vendor="V4")),
            ("Which products are in the Audio category?", t("category_products", category="Audio")),
            (
                "What is connected to KiwiMall within two hops?",
                t("within_hops", node_id="channel:KM", hops=2),
            ),
            (
                "How is promo P012 connected to other things?",
                t("neighbors", node_ids=["promo:P012"]),
            ),
        ]

    def validate(self, query: str) -> str:
        try:
            safe = validate_select(query, {"graph_nodes", "graph_edges"}, max_rows=MAX_RESULTS)
        except SQLValidationError as e:
            raise GraphValidationError(str(e)) from e
        tree = sqlglot.parse_one(safe, read="duckdb")
        with_ = tree.args.get("with_") or tree.args.get("with")
        if with_ is not None and with_.args.get("recursive"):
            bounds = []
            for cmp in tree.find_all(exp.LT, exp.LTE):
                col, lit = cmp.left, cmp.right
                if (
                    isinstance(col, exp.Column)
                    and col.name.lower() in ("depth", "hops")
                    and isinstance(lit, exp.Literal)
                ):
                    v = int(float(lit.this))
                    bounds.append(v if isinstance(cmp, exp.LTE) else v - 1)
            if not bounds:
                raise GraphValidationError(
                    "A recursive query needs a 'depth' column with a limit, e.g. WHERE w.depth < 4."
                )
            if min(bounds) + 1 > MAX_HOPS:
                raise GraphValidationError(f"Paths can be at most {MAX_HOPS} hops long.")
        return safe

    def run(self, query: str) -> pd.DataFrame:
        con = config.connect(read_only=True)
        try:
            return con.execute(query).df()
        finally:
            con.close()

    def subgraph(self, node_ids: list[str], hops: int = 1, limit: int = 60, per_node: int = 8):
        """Focus nodes plus up to `per_node` neighbours each, most useful types first."""
        g = _nx_graph()
        keep = [n for n in node_ids if n in g][:limit]
        frontier = list(keep)
        seen = list(keep)
        for _ in range(hops):
            nxt = []
            for n in frontier:
                nbrs = sorted(
                    set(g.successors(n)) | set(g.predecessors(n)),
                    key=lambda m: (PRIORITY.get(g.nodes[m]["label"], 9), m),
                )
                for m in [m for m in nbrs if m not in seen][:per_node]:
                    if len(seen) < limit:
                        seen.append(m)
                        nxt.append(m)
            frontier = nxt
        sub = g.subgraph(seen)
        nodes = [{"id": n, **sub.nodes[n], "focus": n in keep} for n in sub.nodes]
        links = [
            {"source": u, "target": v, "rel": d["rel_type"], **d.get("props", {})}
            for u, v, d in sub.edges(data=True)
        ]
        return nodes, links

    def shortest_path(self, a: str, b: str) -> list[str]:
        g = _nx_graph().to_undirected(as_view=True)
        try:
            p = nx.shortest_path(g, a, b)
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return []
        return p if len(p) - 1 <= MAX_HOPS else []


@lru_cache(maxsize=1)
def _nx_graph_cached(key: str) -> nx.MultiDiGraph:
    con = config.connect(read_only=True)
    try:
        nodes = con.execute("SELECT node_id, label, props FROM graph_nodes").df()
        edges = con.execute("SELECT src, dst, rel_type, props FROM graph_edges").df()
    finally:
        con.close()
    g = nx.MultiDiGraph()
    for r in nodes.itertuples(index=False):
        props = json.loads(r.props) if isinstance(r.props, str) else (r.props or {})
        g.add_node(r.node_id, label=r.label, name=props.get("name", r.node_id), props=props)
    for r in edges.itertuples(index=False):
        props = json.loads(r.props) if isinstance(r.props, str) else (r.props or {})
        g.add_edge(r.src, r.dst, rel_type=r.rel_type, props=props)
    return g


def _nx_graph() -> nx.MultiDiGraph:
    p = config.db_path()
    st = p.stat()
    return _nx_graph_cached(f"{p}|{st.st_mtime_ns}")
