"""Optional graph backend: Neo4j, queried with Cypher. Turn it on with GRAPH_BACKEND=neo4j.

Connection: NEO4J_URI (default bolt://localhost:7687), NEO4J_USER, NEO4J_PASSWORD.
Load the graph with `uv run python -m copilot.graph.neo4j_backend --load` (or `make data`
when GRAPH_BACKEND=neo4j). Queries run in READ sessions.
"""

from __future__ import annotations

import json
import os
import re

import pandas as pd

from app import config
from copilot.graph.base import MAX_HOPS, MAX_RESULTS, GraphBackend, GraphValidationError

WRITE_WORDS = r"\b(CREATE|MERGE|DELETE|DETACH|SET|REMOVE|DROP|LOAD\s+CSV|FOREACH|CALL\s+\{|IN\s+TRANSACTIONS)\b"
LABELS = ["Product", "Category", "Channel", "Vendor", "Promo", "Event", "Document", "Banana"]


def _q(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "\\'")


class Neo4jBackend(GraphBackend):
    name = "neo4j"
    language = "cypher"

    def __init__(self):
        from neo4j import GraphDatabase

        self.driver = GraphDatabase.driver(
            os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
            auth=(
                os.environ.get("NEO4J_USER", "neo4j"),
                os.environ.get("NEO4J_PASSWORD", "bananalab"),
            ),
        )

    def schema_text(self) -> str:
        return (
            "Every node has an `id` property like 'product:BBD' plus the properties listed. "
            "Return n.id for nodes so the answer can show the graph. Use bounded paths only, "
            "for example -[*1..3]-."
        )

    def template(self, intent: str, **kw) -> str:
        if intent == "substitutes":
            return (
                f"MATCH (p:Product {{sku: '{_q(kw['sku'])}'}})-[r:SUBSTITUTE_OF]->(s:Product)\n"
                "RETURN s.id AS node_id, s.name AS product, r.strength AS strength"
            )
        if intent == "halo":
            return (
                f"MATCH (p:Product {{sku: '{_q(kw['sku'])}'}})-[r:HALO_TO]->(a:Product)\n"
                "RETURN a.id AS node_id, a.name AS accessory, r.attach_rate AS attach_rate ORDER BY attach_rate DESC"
            )
        if intent == "vendors_on_channels":
            parts = " ".join(
                f"MATCH (v)-[:SELLS_ON]->(:Channel {{channel_id: '{_q(c)}'}})"
                for c in kw["channels"]
            )
            return f"MATCH (v:Vendor) {parts}\nRETURN DISTINCT v.id AS node_id, v.name AS vendor"
        if intent == "promos_event_funder":
            return (
                f"MATCH (p:Promo)-[:DURING]->(:Event {{name: '{_q(kw['event'])}'}})\n"
                f"MATCH (p)-[f:FUNDED_BY]->(:Vendor) WHERE f.share > {float(kw.get('threshold', 0.5))}\n"
                "RETURN p.id AS node_id, p.promo_id AS promo_id, p.sku AS sku, p.channel_id AS channel_id, f.share AS vendor_share ORDER BY promo_id"
            )
        if intent == "docs_mentioning":
            parts = "\n".join(f"MATCH (d)-[:MENTIONS]->({{id: '{_q(i)}'}})" for i in kw["node_ids"])
            return f"MATCH (d:Document)\n{parts}\nRETURN DISTINCT d.id AS node_id, d.doc_id AS doc_id, d.name AS title ORDER BY doc_id"
        if intent == "promos_for_product":
            return (
                f"MATCH (p:Promo)-[:APPLIES_TO]->(:Product {{sku: '{_q(kw['sku'])}'}})\n"
                "RETURN p.id AS node_id, p.promo_id AS promo_id, p.channel_id AS channel_id, p.start_date AS start_date, p.discount_pct AS discount_pct ORDER BY start_date"
            )
        if intent == "vendor_channels":
            return (
                f"MATCH (:Vendor {{vendor_id: '{_q(kw['vendor'])}'}})-[:SELLS_ON]->(c:Channel)\n"
                "RETURN c.id AS node_id, c.name AS channel"
            )
        if intent == "category_products":
            return (
                f"MATCH (p:Product)-[:IN_CATEGORY]->(:Category {{name: '{_q(kw['category'])}'}})\n"
                "RETURN p.id AS node_id, p.name AS product"
            )
        if intent == "within_hops":
            h = int(kw.get("hops", 2))
            return (
                f"MATCH path = (a {{id: '{_q(kw['node_id'])}'}})-[*1..{h}]-(n)\nWHERE n <> a\n"
                "RETURN DISTINCT n.id AS node_id, labels(n)[0] AS label, n.name AS name, min(length(path)) AS hops ORDER BY hops"
            )
        if intent == "neighbors":
            ids = ", ".join(f"'{_q(i)}'" for i in kw["node_ids"])
            return (
                f"MATCH (s)-[r]->(d) WHERE s.id IN [{ids}] OR d.id IN [{ids}]\n"
                "RETURN s.id AS src, type(r) AS rel_type, d.id AS dst, s.name AS src_name, d.name AS dst_name"
            )
        raise KeyError(intent)

    def examples(self) -> list[tuple[str, str]]:
        from copilot.graph.duckdb_backend import DuckDBGraphBackend

        # Same 10 questions as the DuckDB backend, written in Cypher.
        return [(q, self._translate(q)) for q, _ in DuckDBGraphBackend().examples()]

    def _translate(self, question: str) -> str:
        t = self.template
        table = {
            "BananaPhone 8 Lite": t("substitutes", sku="BP-8L"),
            "BananaBook 13": t("halo", sku="BBK-13"),
            "both OrangeMart": t("vendors_on_channels", channels=["OM", "KM"]),
            "11.11": t("promos_event_funder", event="11.11", threshold=0.5),
            "Yellow Tech": t("docs_mentioning", node_ids=["vendor:V2", "product:BPD-A"]),
            "BananaWatch 5": t("promos_for_product", sku="BW-5"),
            "Ripe Gadgets": t("vendor_channels", vendor="V4"),
            "Audio": t("category_products", category="Audio"),
            "two hops": t("within_hops", node_id="channel:KM", hops=2),
            "P012": t("neighbors", node_ids=["promo:P012"]),
        }
        return next(v for k, v in table.items() if k in question)

    def validate(self, query: str) -> str:
        q = query.strip().rstrip(";")
        if ";" in q:
            raise GraphValidationError("Write exactly one Cypher query.")
        if re.search(WRITE_WORDS, q, flags=re.I):
            raise GraphValidationError("Only read queries are allowed (MATCH ... RETURN).")
        if re.search(r"\bCALL\b", q, flags=re.I) and not re.search(
            r"\bCALL\s+db\.(labels|relationshipTypes)", q, flags=re.I
        ):
            raise GraphValidationError("Procedure calls are not allowed.")
        if not re.search(r"\bRETURN\b", q, flags=re.I):
            raise GraphValidationError("The query must RETURN something.")
        for m in re.finditer(r"\*\s*(\d*)\s*(\.\.)?\s*(\d*)", q):
            lo, dots, hi = m.groups()
            if m.group(0).strip() == "*" and not lo:
                raise GraphValidationError(f"Paths must be bounded, for example [*1..{MAX_HOPS}].")
            upper = int(hi) if hi else (int(lo) if lo and not dots else None)
            if upper is None or upper > MAX_HOPS:
                raise GraphValidationError(f"Paths can be at most {MAX_HOPS} hops long.")
        m = re.search(r"\bLIMIT\s+(\d+)\s*$", q, flags=re.I)
        if m is None:
            q += f"\nLIMIT {MAX_RESULTS}"
        elif int(m.group(1)) > MAX_RESULTS:
            q = q[: m.start()] + f"LIMIT {MAX_RESULTS}"
        return q

    def run(self, query: str) -> pd.DataFrame:
        import neo4j

        with self.driver.session(default_access_mode=neo4j.READ_ACCESS) as s:
            return pd.DataFrame([r.data() for r in s.run(query)])

    def subgraph(self, node_ids: list[str], hops: int = 1, limit: int = 60, per_node: int = 8):
        import neo4j

        q = (
            "MATCH (a) WHERE a.id IN $ids "
            f"OPTIONAL MATCH (a)-[r*1..{max(1, min(hops, MAX_HOPS))}]-(b) "
            "WITH collect(DISTINCT a) + collect(DISTINCT b) AS ns UNWIND ns AS n WITH DISTINCT n LIMIT $limit "
            "WITH collect(n) AS ns UNWIND ns AS x MATCH (x)-[r]->(y) WHERE y IN ns "
            "RETURN x.id AS src, type(r) AS rel, properties(r) AS props, y.id AS dst, "
            "labels(x)[0] AS sl, x.name AS sn, labels(y)[0] AS dl, y.name AS dn"
        )
        with self.driver.session(default_access_mode=neo4j.READ_ACCESS) as s:
            rows = [r.data() for r in s.run(q, ids=node_ids, limit=limit)]
        nodes = {}
        for r in rows:
            nodes[r["src"]] = {
                "id": r["src"],
                "label": r["sl"],
                "name": r["sn"],
                "focus": r["src"] in node_ids,
            }
            nodes[r["dst"]] = {
                "id": r["dst"],
                "label": r["dl"],
                "name": r["dn"],
                "focus": r["dst"] in node_ids,
            }
        links = [
            {"source": r["src"], "target": r["dst"], "rel": r["rel"], **(r["props"] or {})}
            for r in rows
        ]
        return list(nodes.values()), links

    def load_from_duckdb(self) -> int:
        """Copy graph_nodes and graph_edges from DuckDB into Neo4j (replaces what is there)."""
        con = config.connect(read_only=True)
        nodes = con.execute("SELECT node_id, label, props FROM graph_nodes").df()
        edges = con.execute("SELECT src, dst, rel_type, props FROM graph_edges").df()
        con.close()
        with self.driver.session() as s:
            s.run("MATCH (n) DETACH DELETE n")
            for label in LABELS:
                s.run(f"CREATE INDEX {label.lower()}_id IF NOT EXISTS FOR (n:{label}) ON (n.id)")
                sub = nodes[nodes["label"] == label]
                rows = [
                    {"id": r.node_id, **json.loads(r.props)} for r in sub.itertuples(index=False)
                ]
                s.run(f"UNWIND $rows AS row CREATE (n:{label}) SET n = row", rows=rows)
            for rel in edges["rel_type"].unique():
                sub = edges[edges["rel_type"] == rel]
                rows = [
                    {"src": r.src, "dst": r.dst, "props": json.loads(r.props)}
                    for r in sub.itertuples(index=False)
                ]
                s.run(
                    f"UNWIND $rows AS row MATCH (a {{id: row.src}}), (b {{id: row.dst}}) "
                    f"CREATE (a)-[r:{rel}]->(b) SET r = row.props",
                    rows=rows,
                )
        return len(nodes)


if __name__ == "__main__":
    import sys

    if "--load" in sys.argv:
        n = Neo4jBackend().load_from_duckdb()
        print(f"Loaded {n} nodes into Neo4j.")
