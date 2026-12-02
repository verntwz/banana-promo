# 🍌 Banana Promo Lab

**Banana Promo Lab helps a pricing team decide whether a marketplace promotion is worth what it costs.**

The Simulator gives the numbers. The Copilot makes them easy to ask about.

![Promo Simulator: a BananaBuds promo on KiwiMall that doubles units but loses money](docs/img/simulator.png)

*This past promo doubled units (+103%), and still lost SGD 6,612 for Banana after all effects.*

![Demo](docs/img/demo.gif)

> All names and data in this project are fictional. "Banana", its products, the marketplaces
> OrangeMart and KiwiMall, and the resellers are made up. The data comes from a script.

---

## Why volume is not profit

- **Baseline.** Many promo buyers would have bought anyway. The discount still applies to their units, so Banana pays for sales it already had.
- **Cannibalisation.** Extra units on one channel often come from another channel, or from a similar Banana product. That is not new demand.
- **Pull-forward.** Some shoppers only buy earlier. Sales dip in the two weeks after the promo.
- **Who funds the promo.** The cost to Banana depends on Banana's share of the discount. A vendor- or platform-funded promo can be profitable when the same promo paid by Banana is not.

## What is in the app

| Page | What it does |
| --- | --- |
| **Promo Simulator** | Pick a product, channel, dates, discount and funding split. See the expected profit to Banana, a profit bridge, profit against discount with the break-even point, an interactive impact map, and every assumption with its source. |
| **Compare scenarios** | Up to 3 plans side by side. |
| **Post-mortem** | Measures the real lift of a past promo with difference-in-differences, then writes a one-page summary for leadership. The numbers come from code. The LLM only writes the words. |
| **Promo Copilot** | Ask in plain English. Every answer shows its route, its query, and its sources. |
| **Validation** | Puts every estimate next to the true value from the data generator, with errors. |

A guided product tour (Driver.js) starts on the first visit. Replay it with **▶ Take the tour** in the sidebar.

![Impact map](docs/img/impact_map.png)

## How the Copilot works

```
User question
   │
   ▼
Query rewriter (adds context from the chat history)
   │
   ▼
Router (LLM call with a fixed JSON output: "sql" | "graph" | "rag" | "multi")
   │
   ├── sql   → Text-to-SQL on DuckDB  → rows
   ├── graph → Graph query            → paths and nodes
   ├── rag   → Hybrid retrieval       → document chunks
   └── multi → Agent loop: calls the tools above, max 4 steps (includes GraphRAG)
   │
   ▼
Answer writer (LLM): answers only from tool results, cites each source,
says "I do not know" when the results do not answer the question.
```

| Route | Good for | How it works | Safety checks |
| --- | --- | --- | --- |
| **SQL** | Numbers: units, revenue, discount cost, rankings | Retrieves the 3 most relevant tables and 3 example queries from [`copilot/semantic_layer.yaml`](copilot/semantic_layer.yaml). The LLM writes one DuckDB SELECT. If it fails, the LLM gets the error and fixes it once. | `sqlglot` allows one SELECT on known tables only, adds `LIMIT 1000`, and the query runs on a read-only connection. |
| **Graph** | Relationships: substitutes, accessories, vendors and channels, documents that mention things | The LLM writes SQL (DuckDB backend) or Cypher (Neo4j), guided by the graph schema and 10 examples per backend. | Read-only, paths of at most 4 hops, at most 200 rows. |
| **RAG** | What documents say: vendor agreements, pricing policy, campaign reviews | Metadata filter (role, vendor, year, promo) → vector top 20 + BM25 top 20 → reciprocal rank fusion → cross-encoder rerank → top 5. | Analysts see `public` and `internal` documents. Managers also see `restricted` ones. |

Each answer has a **How I got this** panel with the route, the SQL, the graph query, and the retrieved passages. Graph answers come with an interactive D3.js view.

![Copilot](docs/img/copilot.png)

**No API key?** The app still runs. In offline mode the Copilot uses keyword routing, adapts the closest example query, picks graph query templates, and writes extractive answers. It is less flexible, but it never makes things up.

## How the knowledge graph is stored

The graph is built from the product, channel, vendor, promo and relationship tables, plus entities found in the campaign reviews (by the LLM when one is set, by name matching otherwise). Both backends sit behind one interface, [`copilot/graph/base.py`](copilot/graph/base.py).

| Backend | Storage and query | Choose it when |
| --- | --- | --- |
| **DuckDB (default)** | Two tables, `graph_nodes(node_id, label, props JSON)` and `graph_edges(src, dst, rel_type, props JSON)`. Queries are SQL with recursive CTEs. NetworkX handles shortest paths and neighbourhoods. | You want one file and no extra service. This graph is small (130 nodes, ~500 edges), and SQL is enough. |
| **Neo4j (optional)** | Neo4j Community Edition in Docker (`make neo4j`) or AuraDB Free. Queries are Cypher. Turn it on with `GRAPH_BACKEND=neo4j`. | Queries are path-heavy or deep, the graph grows large, or the team already knows Cypher. |

## Validation: do the methods find the true effects?

The data generator plants known effects. The Validation page compares each estimate with the truth:

| What | Estimate | True value |
| --- | --- | --- |
| Elasticity, all categories | median error 4%, all within ±20% | Phone −1.2, Tablet/Laptop −1.5, Wearable/Audio −2.0, Accessory −2.5 |
| KiwiMall price sensitivity | 1.27× OrangeMart | 1.30× |
| Units taken from other channels | 26% of extra units | 25% |
| Units taken from substitutes | 11% (95% CI 4%–18%) | 15% |
| Pull-forward, next 14 days | 11% (95% CI −3%–26%) | 20% |
| Baseline forecast error (WAPE, 90 days ahead) | LightGBM 8.2% | Seasonal-naive 12.8% (40.5% on event days) |
| Simulator make-or-lose call on 62 past promos | right on 95% | — |

Pull-forward and accessory attach rates are small effects hidden in daily noise, so their intervals are wide. The Validation page shows this openly.

## Evaluation scores

`make eval` runs 40 questions (15 SQL, 10 graph, 10 RAG, 5 multi) from [`eval/questions.yaml`](eval/questions.yaml). SQL is scored by comparing result sets with the gold SQL, not by comparing SQL text. The scores below are saved in [`eval/results/scores_latest.csv`](eval/results/scores_latest.csv).

| Variant | Router | SQL execution | Graph | RAG recall@5 | Multi recall@5 | Answer match | Faithfulness |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Offline mode, rerank off | 85% | 80% | 70% | 90% | 100% | 50% | n/a |

**Read these scores with care.** They come from **offline mode** (no LLM), with the hashing embedder and no reranker, because the build machine had no API key and could not download the models. Offline SQL adapts the closest example query, so it does well on questions that look like the examples and fails on new ones. To score the full LLM pipeline (with reranking, the LLM-as-judge faithfulness score, and Neo4j if it is running), set `ANTHROPIC_API_KEY` (or `LLM_PROVIDER=ollama`) and run `make eval`. It runs every variant: rerank on and off, and both graph backends.

## Quick start

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
make setup   # install dependencies
make data    # generate the data, documents, knowledge graph and search index
make app     # open http://localhost:8501
```

Optional:

```bash
cp .env.example .env   # add ANTHROPIC_API_KEY, or set LLM_PROVIDER=ollama for a local model
make test              # pytest + ruff
make eval              # Copilot scores
make neo4j             # start Neo4j, then: GRAPH_BACKEND=neo4j make data
```

The first `make data` downloads two small models (embeddings and reranker, about 150 MB). Without internet, the app falls back to a built-in hashing embedder and skips reranking.

## Share a live demo from your own PC

The app can run with a **local model** on your PC (LM Studio or any OpenAI-compatible server) and be shared with a fixed public link through **Tailscale Funnel**, with a password page and question limits. No API key and no cost. See **[docs/DEMO-WINDOWS.md](docs/DEMO-WINDOWS.md)**.

## Can it run on GitHub Pages?

Not as it is. GitHub Pages only serves static files. This app needs a Python server (Streamlit, DuckDB, LightGBM), and an LLM key that must never sit in a public web page. Free options that work:

- **Streamlit Community Cloud** or **Hugging Face Spaces**: free hosting for Streamlit apps from a GitHub repo. Put the API key in the host's secrets, or run in offline mode with no key.
- **GitHub Pages for a static demo**: a page with the README, screenshots and the demo GIF works well as a portfolio front page that links to the live app.

## Project layout

```
data/        generate.py (synthetic data with known effects), world.py, docs_gen.py
app/         main.py, views/ (pages), metrics.py, forecast.py, elasticity.py, effects.py,
             simulator.py, postmortem.py, llm.py, components/ (D3.js graph, Driver.js tour)
copilot/     router.py, answer.py, semantic_layer.yaml, sql/, graph/ (base, duckdb, neo4j, build), rag/
eval/        questions.yaml, run_eval.py
tests/       data, metrics, simulator and copilot tests
```

Notes:
- Streamlit page files live in `app/views/`, not `app/pages/`. Streamlit treats a `pages/` folder as its own multipage app, which would clash with the custom navigation.
- D3.js 7.9.0 and Driver.js 1.3.1 ship with the repo (`app/static/vendor/`, with their licenses), so the app needs no CDN.
- All business definitions live in [`app/metrics.py`](app/metrics.py) and are used everywhere: the Simulator, the generator's ground truth, and the Copilot.

## Stack

Python · uv · DuckDB · pandas · LightGBM · statsmodels · scikit-learn · sentence-transformers · Chroma · rank-bm25 · sqlglot · NetworkX · Neo4j (optional) · Streamlit · Plotly · D3.js · Driver.js · pytest · ruff

---

All names and data are fictional. Any resemblance to real companies, products or people is a coincidence.
