"""One interface for both graph backends (DuckDB tables or Neo4j).

The LLM writes a query in the backend's language (SQL or Cypher). We validate it
(read-only, max path length 4, max 200 results), run it, and return rows plus a small
subgraph for the interactive D3 view.
"""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import pandas as pd

MAX_RESULTS = 200
MAX_HOPS = 4

GRAPH_SCHEMA = """Nodes (label: key properties):
- Product: name, sku, category, list_price, unit_margin
- Category: name
- Channel: name, channel_id (OM = OrangeMart, KM = KiwiMall, BSO = Banana Store Online), type
- Vendor: name, vendor_id
- Promo: promo_id, sku, channel_id, start_date, end_date, discount_pct, promo_type, banana_share, vendor_share, platform_share
- Event: name ('9.9', '10.10', '11.11', '12.12', 'Payday', 'Lunar New Year', 'Phone launch')
- Document: name (title), doc_id, doc_type, date, access_level
- Banana: name ('Banana', the brand itself, as a funder)

Edges:
- (Product)-[:IN_CATEGORY]->(Category)
- (Product)-[:SUBSTITUTE_OF {strength}]->(Product)     # discounting the first takes sales from the second
- (Product)-[:HALO_TO {attach_rate}]->(Product)         # device -> accessory that sells with it
- (Vendor)-[:SELLS_ON]->(Channel)
- (Promo)-[:APPLIES_TO]->(Product)
- (Promo)-[:RUNS_ON]->(Channel)
- (Promo)-[:FUNDED_BY {share}]->(Vendor | Channel | Banana)   # Channel = platform voucher
- (Promo)-[:DURING]->(Event)
- (Document)-[:MENTIONS]->(Product | Vendor | Channel | Promo)"""


class GraphValidationError(ValueError):
    pass


@dataclass
class GraphResult:
    query: str
    language: str
    rows: pd.DataFrame | None = None
    nodes: list[dict] = field(default_factory=list)
    links: list[dict] = field(default_factory=list)
    error: str | None = None
    mode: str = "llm"


class GraphBackend(ABC):
    name: str
    language: str

    @abstractmethod
    def examples(self) -> list[tuple[str, str]]:
        """10 example (question, query) pairs for this backend."""

    @abstractmethod
    def validate(self, query: str) -> str:
        """Return a safe query or raise GraphValidationError."""

    @abstractmethod
    def run(self, query: str) -> pd.DataFrame: ...

    @abstractmethod
    def subgraph(
        self, node_ids: list[str], hops: int = 1, limit: int = 60, per_node: int = 8
    ) -> tuple[list[dict], list[dict]]:
        """Nodes and edges around the given node ids (for display and GraphRAG)."""

    @abstractmethod
    def template(self, intent: str, **kw) -> str:
        """A ready-made query for a common question (used offline and as examples)."""


def get_backend(name: str | None = None) -> GraphBackend:
    name = (name or os.environ.get("GRAPH_BACKEND", "duckdb")).lower()
    if name == "neo4j":
        from copilot.graph.neo4j_backend import Neo4jBackend

        return Neo4jBackend()
    from copilot.graph.duckdb_backend import DuckDBGraphBackend

    return DuckDBGraphBackend()


def node_ids_in(df: pd.DataFrame | None) -> list[str]:
    """Find graph node ids (like 'product:BBD') in a result table."""
    if df is None or df.empty:
        return []
    out = []
    for c in df.columns:
        for v in df[c].astype(str).head(MAX_RESULTS):
            if ":" in v and v.split(":", 1)[0] in {
                "product",
                "category",
                "channel",
                "vendor",
                "promo",
                "event",
                "doc",
                "banana",
            }:
                out.append(v)
    return list(dict.fromkeys(out))
