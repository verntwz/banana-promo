# 🍌 Banana Promo Lab

**A decision tool for a pricing team: is this marketplace promotion worth what it costs?**

The **Simulator** estimates the profit of a promo after every hidden effect. The **Copilot** answers plain-English questions about sales, promos and documents, and shows where each answer came from. A **Validation** page checks every estimate against known true values.

![Promo Simulator: a past promo that doubled units and still lost money](docs/img/simulator.png)

*A past promo on KiwiMall: units up 102%, yet Banana lost SGD 7,245 after all effects. The rings show why: new margin paid back only 59% of Banana's cost.*

> All names and data are fictional. "Banana", its products, the marketplaces OrangeMart and KiwiMall, and the resellers are made up. The data comes from a generator with known effects, which is what makes the validation possible.

**Highlights for reviewers**

- **Measurement, not just prediction.** A LightGBM baseline trained only on promo-free days, price elasticity from a log-log regression, and cannibalisation, pull-forward and accessory effects measured on 62 past promos. A difference-in-differences post-mortem for any past promo.
- **Checked against the truth.** The Simulator gets the make-or-lose call right on 97% of past promos, with every estimate shown next to its true value, including the ones it gets wrong.
- **An LLM copilot that cites its sources.** It routes each question to Text-to-SQL, a knowledge graph, or hybrid document search (vectors + BM25 + reranking), says "I do not know" when the sources do not answer, and is scored on a 40-question test set.
- **Runs anywhere.** Local models or an API key, and an offline mode with no LLM at all. 32 tests and lint run in CI.

![Demo](docs/img/demo.gif)

---

## Why volume is not profit

- **Baseline.** Many promo buyers would have bought anyway. The discount still applies to their units, so Banana pays for sales it already had.
- **Cannibalisation.** Extra units on one channel often come from another channel, or from a similar Banana product. That is not new demand.
- **Pull-forward.** Some shoppers only buy earlier. Sales dip in the two weeks after the promo.
- **Who funds the promo.** The cost to Banana depends on its share of the discount. A promo funded by the vendor or the platform can be profitable when the same promo paid by Banana is not.

## What is in the app

| Page | What it does |
| --- | --- |
| **Simulator** | Pick a product, channel, dates, discount and funding split. See the expected profit to Banana, a profit bridge, profit against discount with the break-even point, an interactive impact map, and every assumption with its source. |
| **Compare** | Up to three plans side by side. |
| **Post-mortem** | Measures the real lift of a past promo with difference-in-differences, then writes a one-page summary for leadership. The numbers come from code; the LLM only writes the words. |
| **Copilot** | Ask in plain English. Every answer shows its route, its query and its sources. |
| **Validation** | Every estimate next to the true value from the data generator, errors included. |

A one-minute guided tour starts on the first visit; replay it with **Take the tour** on the Simulator page. The layout adapts to phones: stats become tiles and charts switch to a narrow format.

![Impact map: where the extra units really came from](docs/img/impact_map.png)

## How the Simulator estimates profit

1. **Baseline: what would sell without the promo.** One LightGBM model (Poisson loss) across all products and channels, trained only on clean days: no promo on the product, its substitutes or the same product elsewhere, and not in the 14 days after a promo. Features: product, channel, event (11.11, 12.12, ...), calendar, product age, and 7/14/28-day lags.
2. **Lift: how much more a discount sells.** Units grow by `(1 − discount) ^ elasticity`. Elasticity comes from a log-log regression per category with fixed effects for product, weekday, month and event, and its own slope for the more price-sensitive marketplace.
3. **Where the extra units come from.** Each past promo is compared with its baseline to measure the share of extra units taken from other channels, from substitutes, and bought early, plus accessories sold alongside. Each rate has a bootstrap 95% interval.
4. **Profit to Banana.** New margin from truly new units and accessories, minus Banana's share of the discount on *every* unit sold (including the ones it would have sold anyway), minus fixed costs. All definitions live in [`app/metrics.py`](app/metrics.py) and are shared by the Simulator, the data generator and the Copilot.

## Validation: do the methods find the true effects?

The data generator plants known effects. The Validation page compares each estimate with the truth:

| What | Estimate | True value |
| --- | --- | --- |
| Make-or-lose call on 62 past promos | right on 97% | — |
| Price elasticity, 12 category–channel pairs | median error 3.5% (worst 20%) | Phone −1.2, Tablet/Laptop −1.5, Wearable/Audio −2.0, Accessory −2.5 |
| KiwiMall price sensitivity | 1.32× OrangeMart | 1.30× |
| Units taken from other channels | 24% of extra units (95% CI 18–29%) | 25% |
| Units taken from substitutes | 14% (95% CI 8–20%) | 15% |
| Pull-forward, next 14 days | 12% (95% CI −2–28%) | 20% |
| Baseline forecast error (WAPE, 90 days ahead) | LightGBM 8.1% (11.5% on event days) | Seasonal-naive 12.9% (40.2% on event days) |

Pull-forward is a small effect hidden in daily noise, so its estimate is low and its interval is wide. The page says so rather than hiding it.

![Validation page](docs/img/validation.png)

## How the Copilot works

```
Question ─► Query rewriter (adds chat context) ─► Router (LLM, fixed JSON output)
   ├── sql   → Text-to-SQL on DuckDB   → rows
   ├── graph → Knowledge-graph query   → nodes and paths
   ├── rag   → Hybrid document search  → passages
   └── multi → Agent loop over the tools above, at most 4 steps (includes GraphRAG)
         ▼
Answer writer (LLM): uses only the tool results, cites each source,
says "I do not know" when the results do not answer the question.
```

| Route | Good for | How it works | Safety |
| --- | --- | --- | --- |
| **SQL** | Units, revenue, discount cost, rankings | Picks the 3 most relevant tables and 3 example queries from a [semantic layer](copilot/semantic_layer.yaml). The LLM writes one SELECT; on an error it gets the message and fixes it once. | `sqlglot` allows a single SELECT on known tables, adds `LIMIT 1000`, and runs it read-only. |
| **Graph** | Substitutes, accessories, vendors and channels, documents that mention them | The LLM writes SQL over a node/edge store (or Cypher for the optional Neo4j backend), guided by the schema and examples. | Read-only, at most 4 hops and 200 rows. |
| **RAG** | Vendor agreements, pricing policy, campaign reviews | Metadata filter (role, vendor, year, promo) → vector top 20 + BM25 top 20 → reciprocal rank fusion → cross-encoder rerank → top 5. | Analysts see `public` and `internal` documents; managers also see `restricted` ones. The filter runs before retrieval. |

Each answer has a **How I got this** panel with the route, the query and the retrieved passages; graph answers include an interactive D3.js view.

![Copilot](docs/img/copilot.png)

**No LLM?** The app still runs. Offline, the Copilot uses keyword routing, adapts the closest example query, uses graph query templates and writes extractive answers. It is less flexible, but it does not make things up.

The knowledge graph (about 130 nodes and 500 edges: products, channels, vendors, promos, documents) is stored in two DuckDB tables and queried with recursive SQL, with NetworkX for paths. The same interface ([`copilot/graph/base.py`](copilot/graph/base.py)) also runs on Neo4j (`make neo4j`, then `GRAPH_BACKEND=neo4j`).

## Evaluation scores

`make eval` runs 40 questions (15 SQL, 10 graph, 10 RAG, 5 multi-step) from [`eval/questions.yaml`](eval/questions.yaml). SQL is scored by comparing result sets with a gold query, not by comparing SQL text. Graph answers are scored on the node IDs returned, retrieval on whether the expected documents are in the top 5, and faithfulness by an LLM judge that checks the answer uses only the retrieved sources.

| Setup | Router | SQL execution | Graph | RAG recall@5 | Multi recall@5 | Answer match | Faithfulness |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Local LLM (Qwen2.5 7B), reranker on | 72% | 87% | 40% | 60% | 25% | 64% | 80% |
| Local LLM (Qwen2.5 7B), reranker off | 72% | 87% | 40% | 60% | 25% | 57% | 77% |
| Offline mode (no LLM: rules and templates), earlier run | 85% | 80% | 70% | 90% | 100% | 50% | n/a |

The local-LLM rows ran on 3 Dec 2026 ([`eval/results/scores_latest.csv`](eval/results/scores_latest.csv)). The Neo4j variant was not run.

**What the scores say**

- **Retrieval works; routing is the weak link.** Every RAG question that reached document search found the right document in its top 5 (6 of 6). RAG recall is 60% because the 7B model sent 4 of the 10 document questions to SQL or the graph, where no documents are retrieved. The graph score drops for the same reason: 5 of 10 graph questions were routed elsewhere, some defensibly ("Which products are in the Tablet category?" is a plain SQL lookup), but the score counts only graph output.
- **Multi-step questions are hardest for a small model.** All 5 were routed correctly, but the agent loop found the expected documents for only 1 of the 4 questions that need them, so multi recall is 25%. The offline mode follows a fixed plan and finds all 4.
- **The LLM writes better SQL than the template fallback** (87% vs 80%), because it handles questions that do not look like the examples.
- **Reranking helps the answers** (answer match 57% → 64%, faithfulness 77% → 80%) even though recall@5 is the same, because the best passage moves to the top of the context.
- **The offline router scores higher** because the test questions use the keywords its rules look for. A next step is a hybrid router: keyword rules for clear cases, the LLM for the rest. A larger model than a 7B one running on a laptop should also route better; it has not been scored here.

## Quick start

You need Python 3.11+ and [uv](https://docs.astral.sh/uv/).

```bash
make setup   # install dependencies
make data    # generate the data, documents, knowledge graph and search index
make app     # open http://localhost:8501
```

Optional:

```bash
cp .env.example .env   # add ANTHROPIC_API_KEY, or point it at a local model (LM Studio, Ollama)
make test              # pytest + ruff
make eval              # Copilot scores
make neo4j             # start Neo4j, then: GRAPH_BACKEND=neo4j make data
```

The first `make data` downloads two small models for embeddings and reranking (about 150 MB). Without internet, the app falls back to a built-in hashing embedder and skips reranking.

To share a live demo from a Windows PC with a local model, a fixed public link and a password page, see [docs/DEMO-WINDOWS.md](docs/DEMO-WINDOWS.md).

## Project layout

```
data/        generate.py (synthetic data with known effects), world.py, docs_gen.py
app/         main.py, views/ (pages), metrics.py, forecast.py, elasticity.py, effects.py,
             simulator.py, postmortem.py, llm.py, ui.py, components/ (D3.js graph, Driver.js tour)
copilot/     router.py, answer.py, semantic_layer.yaml, sql/, graph/, rag/
eval/        questions.yaml, run_eval.py, results/
tests/       data, metrics, simulator, copilot and UI tests
```

D3.js 7.9.0 and Driver.js 1.3.1 ship with the repo (`app/static/vendor/`, with their licences), so the app needs no CDN.

## Stack

Python · uv · DuckDB · pandas · LightGBM · statsmodels · scikit-learn · sentence-transformers · Chroma · rank-bm25 · sqlglot · NetworkX · Neo4j (optional) · Streamlit · Plotly · D3.js · Driver.js · pytest · ruff · GitHub Actions

---

All names and data are fictional. Any resemblance to real companies, products or people is a coincidence.
