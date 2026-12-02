"""Embedding and reranking models, with offline fallbacks.

- Embeddings: sentence-transformers `BAAI/bge-small-en-v1.5` by default (EMBEDDING_MODEL).
  If the model cannot load (no internet on first run), we fall back to a hashing
  embedder (word and character n-grams). Force one with EMBEDDING_BACKEND=st|hashing.
- Reranker: cross-encoder `cross-encoder/ms-marco-MiniLM-L-6-v2` (RERANKER_MODEL).
  RERANKER=none turns it off. If it cannot load, retrieval runs without reranking.
"""

from __future__ import annotations

import logging
import os
from functools import lru_cache

import numpy as np

log = logging.getLogger(__name__)

DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
DEFAULT_RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


class HashingEmbedder:
    """Dense vectors from hashed word and character n-grams. No download needed."""

    name = "hashing-v1"

    def __init__(self, dims: int = 1024):
        from sklearn.feature_extraction.text import HashingVectorizer

        self.word = HashingVectorizer(
            n_features=dims,
            ngram_range=(1, 2),
            alternate_sign=False,
            norm=None,
            stop_words="english",
        )
        self.char = HashingVectorizer(
            n_features=dims, analyzer="char_wb", ngram_range=(3, 5), alternate_sign=False, norm=None
        )

    def encode(self, texts: list[str]) -> np.ndarray:
        w = self.word.transform(texts).toarray()
        c = self.char.transform(texts).toarray()
        v = np.hstack([np.log1p(w) * 2.0, np.log1p(c)])
        n = np.linalg.norm(v, axis=1, keepdims=True)
        return v / np.maximum(n, 1e-9)


class STEmbedder:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)
        self.name = model_name

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(
            self.model.encode(list(texts), normalize_embeddings=True, show_progress_bar=False)
        )


@lru_cache(maxsize=1)
def get_embedder():
    backend = os.environ.get("EMBEDDING_BACKEND", "auto").lower()
    if backend in ("auto", "st", "sentence-transformers"):
        try:
            return STEmbedder(os.environ.get("EMBEDDING_MODEL", DEFAULT_EMBEDDING_MODEL))
        except Exception as e:  # noqa: BLE001
            if backend != "auto":
                raise
            log.warning("Embedding model could not load (%s). Using the hashing embedder.", e)
    return HashingEmbedder()


@lru_cache(maxsize=1)
def get_reranker():
    """Return a CrossEncoder, or None when reranking is off or unavailable."""
    mode = os.environ.get("RERANKER", "auto").lower()
    if mode in ("none", "off", "0"):
        return None
    try:
        from sentence_transformers import CrossEncoder

        return CrossEncoder(os.environ.get("RERANKER_MODEL", DEFAULT_RERANKER_MODEL))
    except Exception as e:  # noqa: BLE001
        if mode not in ("auto",):
            raise
        log.warning("Reranker could not load (%s). Retrieval runs without reranking.", e)
        return None


def cosine_top_k(query_vec: np.ndarray, matrix: np.ndarray, k: int) -> list[tuple[int, float]]:
    sims = matrix @ query_vec
    idx = np.argsort(-sims)[:k]
    return [(int(i), float(sims[i])) for i in idx]
