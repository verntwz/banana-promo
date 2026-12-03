"""Build the knowledge graph from the dimension, promo and relationship tables, plus entities
found in the campaign reviews. Writes graph_nodes and graph_edges into DuckDB.

Entities in documents: when an LLM is configured, it extracts the names; we keep only names
that exist in the data. With no LLM, we match the known names in the text.
"""

from __future__ import annotations

import json
import re

import pandas as pd

from app import config, llm
from copilot import entities as ent
from copilot.rag.ingest import parse_doc

EXTRACT_SCHEMA = {
    "type": "object",
    "properties": {
        "products": {"type": "array", "items": {"type": "string"}},
        "vendors": {"type": "array", "items": {"type": "string"}},
        "channels": {"type": "array", "items": {"type": "string"}},
        "promos": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["products", "vendors", "channels", "promos"],
    "additionalProperties": False,
}


def _llm_entities(text: str) -> ent.Entities | None:
    if not llm.available():
        return None
    try:
        out = llm.complete(
            "List the Banana products, vendors, sales channels and promo ids (like P012) that this "
            "document mentions. Use the exact names from the text.\n\n" + text[:6000],
            system="You extract named entities. Reply as JSON.",
            json_schema=EXTRACT_SCHEMA,
            max_tokens=800,
            purpose="graph_entity_extraction",
        )
    except llm.LLMError:
        return None
    # Keep only names that exist in our data.
    return ent.find(" | ".join(out["products"] + out["vendors"] + out["channels"] + out["promos"]))


def build_graph(con=None) -> tuple[pd.DataFrame, pd.DataFrame]:
    own = con is None
    con = con or config.connect(read_only=False)
    q = lambda s: con.execute(s).df()  # noqa: E731
    prod, chan, vend = (
        q("SELECT * FROM dim_product"),
        q("SELECT * FROM dim_channel"),
        q("SELECT * FROM dim_vendor"),
    )
    vc, promo = q("SELECT * FROM dim_vendor_channel"), q("SELECT * FROM fact_promo")
    sub, halo = q("SELECT * FROM rel_product_substitute"), q("SELECT * FROM rel_product_halo")
    cal = q("SELECT date, event_name FROM dim_calendar WHERE event_name IS NOT NULL")

    nodes, edges = [], []

    def node(nid, label, **props):
        nodes.append({"node_id": nid, "label": label, "props": json.dumps(props, default=str)})

    def edge(src, dst, rel, **props):
        edges.append(
            {"src": src, "dst": dst, "rel_type": rel, "props": json.dumps(props, default=str)}
        )

    node("banana:BANANA", "Banana", name="Banana")
    for c in sorted(prod["category"].unique()):
        node(f"category:{c}", "Category", name=c)
    for r in prod.itertuples(index=False):
        node(
            f"product:{r.sku}",
            "Product",
            name=r.name,
            sku=r.sku,
            category=r.category,
            list_price=r.list_price,
            unit_margin=round(r.list_price - r.unit_cost, 2),
        )
        edge(f"product:{r.sku}", f"category:{r.category}", "IN_CATEGORY")
    for r in chan.itertuples(index=False):
        node(
            f"channel:{r.channel_id}", "Channel", name=r.name, channel_id=r.channel_id, type=r.type
        )
    for r in vend.itertuples(index=False):
        node(f"vendor:{r.vendor_id}", "Vendor", name=r.name, vendor_id=r.vendor_id)
    for r in vc.itertuples(index=False):
        edge(f"vendor:{r.vendor_id}", f"channel:{r.channel_id}", "SELLS_ON")
    for r in sub.itertuples(index=False):
        edge(
            f"product:{r.sku}", f"product:{r.substitute_sku}", "SUBSTITUTE_OF", strength=r.strength
        )
    for r in halo.itertuples(index=False):
        for s in prod.loc[prod["category"] == r.device_sku_or_category, "sku"]:
            edge(f"product:{s}", f"product:{r.accessory_sku}", "HALO_TO", attach_rate=r.attach_rate)
    for ev in sorted(cal["event_name"].unique()):
        node(f"event:{ev}", "Event", name=ev)
    cal["date"] = pd.to_datetime(cal["date"])
    for r in promo.itertuples(index=False):
        pid = f"promo:{r.promo_id}"
        node(
            pid,
            "Promo",
            name=r.promo_id,
            promo_id=r.promo_id,
            sku=r.sku,
            channel_id=r.channel_id,
            start_date=r.start_date,
            end_date=r.end_date,
            discount_pct=r.discount_pct,
            promo_type=r.promo_type,
            fixed_cost=r.fixed_cost,
            banana_share=r.banana_share,
            vendor_share=r.vendor_share,
            platform_share=r.platform_share,
        )
        edge(pid, f"product:{r.sku}", "APPLIES_TO")
        edge(pid, f"channel:{r.channel_id}", "RUNS_ON")
        if r.banana_share > 0:
            edge(pid, "banana:BANANA", "FUNDED_BY", share=r.banana_share)
        if r.vendor_share > 0:
            edge(pid, f"vendor:{r.vendor_id}", "FUNDED_BY", share=r.vendor_share)
        if r.platform_share > 0:
            edge(pid, f"channel:{r.channel_id}", "FUNDED_BY", share=r.platform_share)
        on = cal[
            (cal["date"] >= pd.Timestamp(r.start_date)) & (cal["date"] <= pd.Timestamp(r.end_date))
        ]
        for ev in sorted(on["event_name"].unique()):
            edge(pid, f"event:{ev}", "DURING")

    for path in sorted(config.docs_dir().glob("*.md")):
        meta, body = parse_doc(path.read_text(encoding="utf-8"))
        did = f"doc:{meta['doc_id']}"
        node(
            did,
            "Document",
            name=meta.get("title", meta["doc_id"]),
            doc_id=meta["doc_id"],
            doc_type=meta.get("doc_type"),
            date=meta.get("date"),
            access_level=meta.get("access_level"),
        )
        found = None
        if meta.get("doc_type") == "campaign_review":
            found = _llm_entities(body)
        found = found or ent.find(body)
        # Front matter is reliable: add it too.
        if meta.get("vendor_id"):
            found.vendors.append(meta["vendor_id"])
        if meta.get("channel_id"):
            found.channels.append(meta["channel_id"])
        if meta.get("promo_id"):
            found.promos.append(meta["promo_id"])
        valid_promos = set(promo["promo_id"])
        targets = (
            [f"product:{s}" for s in found.products]
            + [f"vendor:{v}" for v in found.vendors]
            + [f"channel:{c}" for c in found.channels]
            + [f"promo:{p}" for p in found.promos if p in valid_promos]
        )
        for t in dict.fromkeys(targets):
            if not re.match(r"vendor:V0", t):
                edge(did, t, "MENTIONS")

    n, e = pd.DataFrame(nodes), pd.DataFrame(edges).drop_duplicates(["src", "dst", "rel_type"])
    con.execute("DROP TABLE IF EXISTS graph_nodes")
    con.execute("DROP TABLE IF EXISTS graph_edges")
    con.register("n_df", n)
    con.register("e_df", e)
    con.execute(
        "CREATE TABLE graph_nodes AS SELECT node_id, label, CAST(props AS JSON) AS props FROM n_df"
    )
    con.execute(
        "CREATE TABLE graph_edges AS SELECT src, dst, rel_type, CAST(props AS JSON) AS props FROM e_df"
    )
    if own:
        con.close()
    return n, e
