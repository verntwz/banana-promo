"""Query rewriter and router.

The rewriter turns a follow-up ("and on KiwiMall?") into a full question using the chat
history. The router picks one route with a fixed JSON output: sql | graph | rag | multi.
With no LLM, both use simple rules.
"""

from __future__ import annotations

import re

from app import llm
from copilot import entities

ROUTES = ["sql", "graph", "rag", "multi"]
ROUTE_SCHEMA = {
    "type": "object",
    "properties": {"route": {"type": "string", "enum": ROUTES}, "reason": {"type": "string"}},
    "required": ["route", "reason"],
    "additionalProperties": False,
}
REWRITE_SCHEMA = {
    "type": "object",
    "properties": {"question": {"type": "string"}},
    "required": ["question"],
    "additionalProperties": False,
}

ROUTER_SYSTEM = """You route questions about Banana's promos (a fictional electronics brand) to one tool.
- sql: numbers from the sales and promo tables: units, revenue, discount cost, counts, lists of promos, trends, rankings.
- graph: relationships: substitutes, accessories that sell together, which vendor sells on which channel, which promos link to which events or funders, which documents mention which entities.
- rag: what documents say: vendor agreements (funding rules, penalties, price matching, minimum advertised price, stock), pricing policy (discount limits, approvals, brand rules), campaign reviews (what happened, what went wrong, lessons).
- multi: the question needs two of the above, for example numbers and the reason from a review, or a relationship and what a document says about it.
Reply as JSON: {"route": "...", "reason": "one short sentence"}."""

GRAPH_CUES = [
    r"lose sales",
    r"substitut",
    r"cannibali[sz]",
    r"connected",
    r"relationship",
    r"\blinked?\b",
    r"sell on both",
    r"which vendors sell",
    r"sells? on",
    r"\bmention",
    r"sell together",
    r"accessor(y|ies) .*(with|sell)",
    r"\bhalo\b",
    r"attach",
    r"funded (more|less) than",
    r"which documents",
    r"in the .* category",
]
RAG_CUES = [
    r"\bwhy\b",
    r"lesson",
    r"polic",
    r"agreement",
    r"clause",
    r"penalt",
    r"went wrong",
    r"guideline",
    r"approv",
    r"\brules?\b",
    r"advertised price",
    r"\breview",
    r"price.match",
    r"stock commitment",
    r"what did .* say",
    r"what happened",
    r"brand",
    r"\blimit\b",
    r"allowed",
]
SQL_CUES = [
    r"how many",
    r"how much",
    r"\btotal\b",
    r"average",
    r"revenue",
    r"\bunits\b",
    r"\btop\b",
    r"trend",
    r"per month",
    r"by month",
    r"\blist\b",
    r"biggest",
    r"highest",
    r"lowest",
    r"most",
    r"return rate",
    r"margin",
    r"spend",
    r"cost",
    r"\bsold\b",
    r"best.selling",
]


def _hits(cues: list[str], q: str) -> int:
    return sum(bool(re.search(c, q)) for c in cues)


def route_offline(question: str) -> tuple[str, str]:
    q = question.lower()
    g, r, s = _hits(GRAPH_CUES, q), _hits(RAG_CUES, q), _hits(SQL_CUES, q)
    if (
        r
        and (s or g)
        and re.search(r"\band (why|what|explain)|\bexplain\b|lessons? .* (units|numbers)", q)
    ):
        return "multi", "The question asks for facts and an explanation."
    if g and r:
        return "multi", "The question links relationships with what documents say."
    if s and r and re.search(r"\bwhy\b|went wrong|lesson", q):
        return "multi", "The question asks for numbers and the reason behind them."
    if g >= max(r, s) and g > 0:
        return (
            "graph",
            "The question is about relationships between products, vendors, channels or documents.",
        )
    if r > s:
        return "rag", "The question is about what a document or policy says."
    if s:
        return "sql", "The question asks for numbers from the sales and promo tables."
    if r:
        return "rag", "The question is about what a document says."
    return "rag", "No clear signal, so I search the documents."


def route(question: str) -> tuple[str, str]:
    if not llm.available():
        return route_offline(question)
    try:
        out = llm.complete(
            f"Question: {question}",
            ROUTER_SYSTEM,
            json_schema=ROUTE_SCHEMA,
            max_tokens=300,
            purpose="router",
        )
        if out.get("route") in ROUTES:
            return out["route"], out.get("reason", "")
    except llm.LLMError:
        pass
    return route_offline(question)


PRONOUNS = r"\b(it|its|that|this|they|them|those|these|same|there)\b"


def rewrite(question: str, history: list[dict]) -> str:
    """Make a follow-up question stand alone. `history` is a list of {"role", "content"}."""
    users = [h["content"] for h in history if h["role"] == "user"]
    if not users:
        return question
    if llm.available():
        convo = "\n".join(f"{h['role']}: {h['content'][:400]}" for h in history[-6:])
        try:
            out = llm.complete(
                f"Chat so far:\n{convo}\n\nNew question: {question}\n\nRewrite the new question so it "
                "stands alone (fill in products, channels, vendors, promos or dates from the chat). "
                "If it already stands alone, return it unchanged.",
                "You rewrite follow-up questions. Reply as JSON.",
                json_schema=REWRITE_SCHEMA,
                max_tokens=300,
                purpose="rewrite",
            )
            return str(out.get("question", "")).strip() or question
        except (llm.LLMError, AttributeError):
            return question
    e = entities.find(question)
    short = len(question.split()) <= 6 or re.search(PRONOUNS, question.lower())
    if short and not e.products and not e.promos:
        prev = entities.find(users[-1])
        names = []
        from data import world as W

        names += [W.PRODUCT[s]["name"] for s in prev.products]
        names += [W.CHANNEL_NAME[c] for c in prev.channels if c not in e.channels]
        names += prev.promos + [W.VENDOR_NAME[v] for v in prev.vendors]
        if re.match(r"^(and|what about|how about)\b", question.lower()) and len(users[-1]) > 0:
            base = users[-1]
            for c in e.channels:  # swap the channel in the previous question
                for old in prev.channels:
                    base = base.replace(W.CHANNEL_NAME[old], W.CHANNEL_NAME[c])
            return base if e.channels else f"{question} ({users[-1]})"
        if names:
            return f"{question} (about {', '.join(names)})"
    return question
