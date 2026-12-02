"""Build everything the Copilot needs after `data/generate.py`: graph tables and the RAG index."""

from __future__ import annotations

import os

from app import config


def main() -> None:
    from copilot.graph.build import build_graph
    from copilot.rag.ingest import ingest

    n, e = build_graph()
    print(
        f"Knowledge graph: {len(n)} nodes, {len(e)} edges (DuckDB tables graph_nodes, graph_edges)."
    )
    ingest()
    if os.environ.get("GRAPH_BACKEND", "duckdb").lower() == "neo4j":
        from copilot.graph.neo4j_backend import Neo4jBackend

        print(f"Neo4j: loaded {Neo4jBackend().load_from_duckdb()} nodes.")
    print(f"Done. Data folder: {config.data_dir()}")


if __name__ == "__main__":
    main()
