.PHONY: setup data app test lint eval eval-full neo4j clean

setup:  ## Install Python dependencies
	uv sync

data:  ## Generate the synthetic data, documents and search index
	uv run python -m data.generate
	uv run python -m copilot.build_all

app:  ## Start the Streamlit app
	uv run streamlit run app/main.py

test:  ## Run tests and lint
	uv run pytest
	uv run ruff check .

lint:
	uv run ruff check .

eval:  ## Score the Copilot (router, SQL, graph, RAG)
	uv run python -m eval.run_eval

eval-full:  ## Score with and without reranking, and on both graph backends
	uv run python -m eval.run_eval --all-variants

neo4j:  ## Start the optional Neo4j graph database
	docker compose up -d neo4j

clean:
	rm -rf .cache data/banana.duckdb data/ground_truth.json data/docs/*.md data/rag_index
