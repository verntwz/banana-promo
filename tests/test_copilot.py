import os

import pytest


@pytest.fixture(scope="module")
def built(data_dir):
    os.environ["LLM_PROVIDER"] = "offline"
    os.environ["EMBEDDING_BACKEND"] = "hashing"
    os.environ["RERANKER"] = "none"
    from copilot.graph.build import build_graph
    from copilot.rag.ingest import ingest
    from copilot.rag.retrieve import reset_cache

    n, e = build_graph()
    stats = ingest(verbose=False)
    reset_cache()
    return n, e, stats


def test_sql_validation_blocks_unsafe_queries():
    from copilot.sql.validate import SQLValidationError, validate_select

    known = {"fact_promo"}
    assert validate_select("select * from fact_promo", known).endswith("LIMIT 1000")
    for bad in [
        "drop table fact_promo",
        "select * from secret_table",
        "select 1; select 2",
        "select * from read_csv('x.csv')",
        "update fact_promo set sku = 'x'",
    ]:
        with pytest.raises(SQLValidationError):
            validate_select(bad, known)


def test_semantic_layer_examples_run(built):
    from app import config
    from copilot.sql.text_to_sql import layer

    ex = layer()["examples"]
    assert len(ex) == 15
    con = config.connect()
    for e in ex:
        con.execute(e["sql"]).df()
    con.close()


def test_offline_text_to_sql(built):
    from copilot.sql.text_to_sql import answer

    r = answer("How many units were sold during the promo P005?")
    assert r.error is None and r.rows.iloc[0]["promo_id"] == "P005"


def test_graph_built_with_all_edge_types(built):
    n, e, _ = built
    assert set(n["label"]) >= {
        "Product",
        "Category",
        "Channel",
        "Vendor",
        "Promo",
        "Event",
        "Document",
    }
    assert set(e["rel_type"]) >= {
        "IN_CATEGORY",
        "SUBSTITUTE_OF",
        "HALO_TO",
        "SELLS_ON",
        "APPLIES_TO",
        "RUNS_ON",
        "FUNDED_BY",
        "DURING",
        "MENTIONS",
    }


def test_graph_examples_answer_spec_questions(built):
    from copilot.graph.duckdb_backend import DuckDBGraphBackend

    b = DuckDBGraphBackend()
    rows = {q: b.run(b.validate(sql)) for q, sql in b.examples()}
    subs = rows["Which products may lose sales if we discount the BananaPhone 8 Lite?"]
    assert list(subs["node_id"]) == ["product:BP-8"]
    both = rows["Which vendors sell on both OrangeMart and KiwiMall?"]
    assert set(both["vendor"]) == {"Peel & Co", "Yellow Tech Retail"}


def test_graph_validators_both_backends():
    from copilot.graph.base import GraphValidationError
    from copilot.graph.duckdb_backend import DuckDBGraphBackend
    from copilot.graph.neo4j_backend import Neo4jBackend

    d = DuckDBGraphBackend()
    with pytest.raises(GraphValidationError):
        d.validate(
            "WITH RECURSIVE w(n, depth) AS (SELECT 'a', 0 UNION SELECT e.dst, w.depth + 1 "
            "FROM w JOIN graph_edges e ON e.src = w.n WHERE w.depth < 9) SELECT * FROM w"
        )
    neo = Neo4jBackend.__new__(Neo4jBackend)  # no server needed to validate
    for _q, cypher in neo.examples():
        assert "LIMIT" in neo.validate(cypher)
    for bad in [
        "MATCH (a)-[*]-(b) RETURN a",
        "MATCH (a)-[*1..6]-(b) RETURN a",
        "MATCH (n) DETACH DELETE n",
    ]:
        with pytest.raises(GraphValidationError):
            neo.validate(bad)


def test_rag_reindexes_only_changed_docs(built, data_dir):
    from copilot.rag.ingest import ingest

    assert built[2]["chunks"] >= 31
    again = ingest(verbose=False)
    assert again["re_indexed"] == 0


def test_rag_respects_roles(built):
    from copilot.rag.retrieve import search

    q = "What is Peel & Co's penalty for breaking the minimum advertised price?"
    manager = search(q, "manager")
    analyst = search(q, "analyst")
    assert manager[0].doc_id == "AGR-V1"
    assert all(h.meta["access_level"] != "restricted" for h in analyst)


def test_router_offline():
    from copilot.router import route_offline

    assert route_offline("How many units did we sell last month?")[0] == "sql"
    assert route_offline("Which vendors sell on both OrangeMart and KiwiMall?")[0] == "graph"
    assert route_offline("What does the pricing policy say about approvals?")[0] == "rag"


def test_ask_end_to_end_offline(built):
    from copilot.answer import ask

    a = ask("Which products may lose sales if we discount the BananaPhone 8 Lite?")
    assert a.route == "graph" and "BananaPhone 8" in a.answer and "[Graph]" in a.answer
    a = ask(
        "What is Peel & Co's penalty for breaking the minimum advertised price?", role="manager"
    )
    assert "5,000" in a.answer and "[D1]" in a.answer
    a = ask("What is the weather in Paris?")
    assert "I do not know" in a.answer


def test_rewriter_offline():
    from copilot.router import rewrite

    hist = [
        {
            "role": "user",
            "content": "How many units of BananaBuds did we sell on KiwiMall last month?",
        },
        {"role": "assistant", "content": "1,950"},
    ]
    assert "OrangeMart" in rewrite("And on OrangeMart?", hist)
    assert "BananaBuds" in rewrite("And on OrangeMart?", hist)
