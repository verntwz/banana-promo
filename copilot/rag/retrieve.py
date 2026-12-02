"""Hybrid retrieval: metadata filter -> vector top 20 + BM25 top 20 -> RRF -> rerank -> top 5."""

from __future__ import annotations

import os
import pickle
import re
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from rank_bm25 import BM25Okapi

from copilot import entities
from copilot.models import get_embedder, get_reranker
from copilot.rag.ingest import _collection, index_dir

ROLE_ACCESS = {"analyst": ["public", "internal"], "manager": ["public", "internal", "restricted"]}
RRF_K = 60


@dataclass
class Hit:
    chunk_id: str
    doc_id: str
    title: str
    section: str
    text: str
    meta: dict
    score: float
    vector_rank: int | None = None
    bm25_rank: int | None = None
    rerank_score: float | None = None


def _tok(text: str) -> list[str]:
    return re.findall(r"[a-z0-9][a-z0-9.+&-]*", text.lower())


@lru_cache(maxsize=1)
def _bm25():
    with (index_dir() / "bm25.pkl").open("rb") as f:
        chunks = pickle.load(f)
    return chunks, BM25Okapi([_tok(c["text"]) for c in chunks])


def reset_cache() -> None:
    _bm25.cache_clear()


def build_filter(question: str, role: str) -> dict:
    """Metadata filter: access level by role, plus vendor or year when the question names one."""
    f: dict = {"access_level": ROLE_ACCESS.get(role, ROLE_ACCESS["analyst"])}
    e = entities.find(question)
    if len(e.vendors) == 1 and e.vendors[0] != "V0":
        f["vendor_id"] = e.vendors[0]
    if e.years:
        f["years"] = [str(y) for y in e.years]
    return f


def _passes(meta: dict, f: dict) -> bool:
    if meta.get("access_level") not in f["access_level"]:
        return False
    if "vendor_id" in f and meta.get("vendor_id") not in (f["vendor_id"], ""):
        return False
    if "years" in f and not any(str(meta.get("date", "")).startswith(y) for y in f["years"]):
        return False
    return True


def _chroma_where(f: dict) -> dict:
    clauses = [{"access_level": {"$in": f["access_level"]}}]
    if "vendor_id" in f:
        clauses.append({"vendor_id": {"$in": [f["vendor_id"], ""]}})
    return clauses[0] if len(clauses) == 1 else {"$and": clauses}


def search(
    question: str, role: str = "analyst", k: int = 5, rerank: bool | None = None, k_each: int = 20
) -> list[Hit]:
    if rerank is None:
        rerank = os.environ.get("RERANKER", "auto").lower() not in ("none", "off", "0")
    f = build_filter(question, role)
    emb = get_embedder()
    # Vector search (filtered in Chroma; the year filter is applied after).
    col = _collection(emb.name)
    res = col.query(
        query_embeddings=emb.encode([question]).tolist(),
        n_results=k_each * 2,
        where=_chroma_where(f),
        include=["documents", "metadatas", "distances"],
    )
    vec = [
        (cid, doc, meta)
        for cid, doc, meta in zip(
            res["ids"][0], res["documents"][0], res["metadatas"][0], strict=True
        )
        if _passes(meta, f)
    ][:k_each]
    # BM25 search on the same filter.
    chunks, bm25 = _bm25()
    scores = bm25.get_scores(_tok(question))
    order = [i for i in np.argsort(-scores) if _passes(chunks[i]["meta"], f) and scores[i] > 0][
        :k_each
    ]
    # Reciprocal rank fusion.
    fused: dict[str, Hit] = {}
    for rank, (cid, doc, meta) in enumerate(vec, start=1):
        h = fused.setdefault(
            cid,
            Hit(
                cid, meta["doc_id"], meta.get("title", ""), meta.get("section", ""), doc, meta, 0.0
            ),
        )
        h.score += 1 / (RRF_K + rank)
        h.vector_rank = rank
    for rank, i in enumerate(order, start=1):
        c = chunks[i]
        h = fused.setdefault(
            c["chunk_id"],
            Hit(
                c["chunk_id"],
                c["doc_id"],
                c["meta"].get("title", ""),
                c["section"],
                c["text"],
                c["meta"],
                0.0,
            ),
        )
        h.score += 1 / (RRF_K + rank)
        h.bm25_rank = rank
    # A promo id in the question is a strong signal: lift that promo's documents.
    named = set(entities.find(question).promos)
    if named:
        for i in range(len(chunks)):
            c = chunks[i]
            if c["meta"].get("promo_id") in named and _passes(c["meta"], f):
                h = fused.setdefault(
                    c["chunk_id"],
                    Hit(
                        c["chunk_id"],
                        c["doc_id"],
                        c["meta"].get("title", ""),
                        c["section"],
                        c["text"],
                        c["meta"],
                        0.0,
                    ),
                )
                h.score += 1 / (RRF_K + 1)
    hits = sorted(fused.values(), key=lambda h: -h.score)
    model = get_reranker() if rerank else None
    if model is not None and hits:
        cand = hits[:k_each]
        rs = model.predict([(question, h.text) for h in cand])
        for h, s in zip(cand, rs, strict=True):
            h.rerank_score = float(s)
        hits = sorted(cand, key=lambda h: -h.rerank_score)
    return hits[:k]


def reranker_active() -> bool:
    return (
        os.environ.get("RERANKER", "auto").lower() not in ("none", "off", "0")
        and get_reranker() is not None
    )
