"""Promo Copilot page: ask in plain English, see the answer and its sources."""

from __future__ import annotations

import os

import pandas as pd
import plotly.express as px
import streamlit as st

from app import demo, llm, ui
from app.components import d3graph

ui.setup_page("Promo Copilot")
st.title("Promo Copilot")
st.markdown(
    '<p class="muted">Ask about sales, promos, vendors and campaign reviews in plain English. '
    "Every answer shows where it came from.</p>",
    unsafe_allow_html=True,
)
if not ui.data_ready():
    st.stop()
demo.welcome("copilot")

ss = st.session_state
ss.setdefault("chat", [])  # list of {"role", "content", "result"}

# ---------------------------------------------------------------- settings bar
with st.container(border=True, key="copilot_settings"):
    c1, c2, c3, c4 = st.columns([1.2, 1, 1, 1.4])
    role = (
        c1.segmented_control(
            "I am a",
            ["Analyst", "Manager"],
            default="Analyst",
            key="cp_role",
            help="Analysts see public and internal documents. Managers also see restricted ones, such as vendor agreements.",
        )
        or "Analyst"
    )
    # Offer Neo4j only when it is configured, so demo visitors cannot pick a store that is not running.
    stores = (
        ["duckdb", "neo4j"] if os.environ.get("NEO4J_URI") or not demo.enabled() else ["duckdb"]
    )
    backend = c2.selectbox(
        "Graph store",
        stores,
        key="cp_backend",
        format_func={"duckdb": "DuckDB tables", "neo4j": "Neo4j"}.get,
        help="DuckDB needs nothing extra. Neo4j needs `make neo4j` first.",
    )
    rerank = c3.toggle(
        "Rerank passages",
        value=True,
        key="cp_rerank",
        help="Reorder document passages with a cross-encoder model.",
    )
    c4.markdown(
        f'<div class="muted" style="padding-top:.4rem">Model: <b>{llm.describe()}</b></div>',
        unsafe_allow_html=True,
    )
    if not llm.available():
        c4.caption(
            "No LLM key found, so answers use simple rules and templates. Set ANTHROPIC_API_KEY "
            "(or use Ollama) for full answers."
        )
os.environ["GRAPH_BACKEND"] = backend
os.environ["RERANKER"] = "auto" if rerank else "none"

SUGGESTIONS = {
    "📊 Numbers": [
        "How many units of BananaBuds did we sell on KiwiMall last month?",
        "Which promos had the biggest discount cost to Banana?",
    ],
    "🕸️ Relationships": [
        "Which products may lose sales if we discount the BananaPhone 8 Lite?",
        "Which vendors sell on both OrangeMart and KiwiMall?",
        "Which documents mention Yellow Tech Retail and the BananaPad Air?",
    ],
    "📄 Documents": [
        "What is the maximum discount allowed for laptops?",
        "What is Peel & Co's penalty for breaking the minimum advertised price?",
    ],
    "🧩 Mixed": [
        "Why did sales drop on KiwiMall during the BananaBuds 11.11 promo, and how many units did we sell?"
    ],
}


def node_view(g) -> None:
    nodes = [
        {
            "id": n["id"],
            "label": (n.get("name") or n["id"])[:30],
            "kind": n.get("label"),
            "legend": n.get("label"),
            "value": 3 if n.get("focus") else 1,
            "tooltip": f"<b>{n.get('label')}</b><br>{n.get('name') or n['id']}",
        }
        for n in g.nodes
    ]
    ids = {n["id"] for n in nodes}
    links = [
        {
            "source": lk["source"],
            "target": lk["target"],
            "kind": "neutral",
            "label": lk["rel"].replace("_", " ").lower(),
            "value": 1,
        }
        for lk in g.links
        if lk["source"] in ids and lk["target"] in ids
    ]
    d3graph.render(nodes, links, height=420, distance=110)


def show_table(df: pd.DataFrame) -> None:
    st.dataframe(df, hide_index=True, width="stretch")
    num = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cat = [c for c in df.columns if c not in num]
    if 2 <= len(df) <= 40 and len(num) == 1 and len(cat) >= 1:
        x = cat[0]
        fig = px.bar(df, x=x, y=num[0], color_discrete_sequence=[ui.GOLD])
        if pd.api.types.is_datetime64_any_dtype(df[x]):
            fig = px.line(df, x=x, y=num[0], markers=True, color_discrete_sequence=[ui.GOLD])
        fig.update_layout(height=300, plot_bgcolor="white", margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, width="stretch")


ROUTE_LABEL = {
    "sql": "📊 Numbers (SQL)",
    "graph": "🕸️ Relationships (graph)",
    "rag": "📄 Documents (search)",
    "multi": "🧩 Several tools",
}


def render_answer(r) -> None:
    st.markdown(r.answer)
    for s in r.sql:
        if s.rows is not None and not s.rows.empty and s.rows.shape != (1, 1):
            show_table(s.rows)
    for g in r.graph:
        if g.rows is not None and not g.rows.empty and len(g.rows.columns) > 1:
            st.dataframe(
                g.rows.drop(columns=[c for c in ("node_id",) if c in g.rows]).head(50),
                hide_index=True,
                width="stretch",
            )
        if g.nodes:
            st.caption(
                "Knowledge graph around the answer. Bigger circles are the ones in the answer. Drag to explore."
            )
            node_view(g)
    src = r.sources()
    if src:
        chips = " ".join(
            f'<span class="pill" title="{s["detail"] or ""}">[{s["tag"]}] {s["label"]}'
            + (f" · {s['access_level']}" if s.get("access_level") else "")
            + "</span>"
            for s in src
        )
        st.markdown(
            f"<div style='margin-top:.4rem'><b>Sources</b><br>{chips}</div>", unsafe_allow_html=True
        )
    with st.expander("🔍 How I got this"):
        st.markdown(f"**Route:** {ROUTE_LABEL.get(r.route, r.route)} — {r.route_reason}")
        if r.rewritten != r.question:
            st.markdown(f"**Question after adding chat context:** {r.rewritten}")
        if len(r.steps) > 1 or r.route == "multi":
            st.markdown(
                "**Steps:**\n"
                + "\n".join(
                    f"{i}. `{s.tool}` → {s.summary}" + (f" _(why: {s.reason})_" if s.reason else "")
                    for i, s in enumerate(r.steps, 1)
                )
            )
        for s in r.sql:
            st.markdown(
                f"**SQL** ({s.mode}, {s.attempts} attempt{'s' if s.attempts != 1 else ''}). "
                f"Tables used: {', '.join(s.tables)}."
            )
            if s.sql:
                st.code(s.sql, language="sql")
            if s.error:
                st.warning(s.error)
        for g in r.graph:
            if g.query:
                st.markdown(f"**Graph query** ({g.language}, {g.mode})")
                st.code(g.query, language="sql" if g.language == "sql" else "cypher")
            if g.error:
                st.warning(g.error)
        if r.graph_facts:
            st.markdown("**Graph facts used:**\n" + "\n".join(f"- {f}" for f in r.graph_facts[:12]))
        for i, h in enumerate(r.chunks, 1):
            ranks = f"vector #{h.vector_rank or '–'}, keyword #{h.bm25_rank or '–'}"
            if h.rerank_score is not None:
                ranks += f", rerank {h.rerank_score:.2f}"
            st.markdown(
                f"**[D{i}] {h.doc_id}** · {h.section} · _{h.meta.get('access_level')}_ · {ranks}"
            )
            st.text(h.text[:900])


# ---------------------------------------------------------------- suggestions
if not ss.chat:
    st.markdown("#### Try a question")
    cols = st.columns(len(SUGGESTIONS))
    for col, (group, qs) in zip(cols, SUGGESTIONS.items(), strict=True):
        col.markdown(f"**{group}**")
        for q in qs:
            if col.button(q, key=f"sug_{q}", width="stretch"):
                ss.pending = q
                st.rerun()

for msg in ss.chat:
    with st.chat_message(msg["role"], avatar="🧑‍💼" if msg["role"] == "user" else "🍌"):
        if msg["role"] == "user":
            st.markdown(msg["content"])
        else:
            render_answer(msg["result"])

question = st.chat_input("Ask about promos, sales, vendors or reviews…") or ss.pop("pending", None)
if question:
    from copilot.answer import ask

    history = [{"role": m["role"], "content": m["content"]} for m in ss.chat]
    with st.chat_message("user", avatar="🧑‍💼"):
        st.markdown(question)
    with st.chat_message("assistant", avatar="🍌"):
        use_llm, note = demo.use_llm_for_next_question()
        llm.force_offline(not use_llm)
        if note:
            st.caption(f"ℹ️ {note}")
        with st.spinner("Thinking…"):
            try:
                result = ask(question, history, role=role.lower())
            except Exception as e:  # noqa: BLE001
                st.error(f"Something went wrong: {e}")
                st.stop()
        render_answer(result)
    ss.chat += [
        {"role": "user", "content": question},
        {"role": "assistant", "content": result.answer, "result": result},
    ]

if ss.chat and st.button("🧹 New chat"):
    ss.chat = []
    st.rerun()
