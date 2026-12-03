"""Ingest the markdown documents into a hybrid search index.

1. Parse each document and keep the front matter as metadata.
2. Chunk by heading. Target 300-600 tokens with a 50-token overlap. Each chunk starts with
   the document title and the section heading.
3. Embed the chunks (see copilot/models.py).
4. Store them in Chroma (persistent local folder) and build a BM25 index.
5. Re-index only documents whose content hash changed.

Run: uv run python -m copilot.rag.ingest
"""

from __future__ import annotations

import hashlib
import json
import pickle
import re
from dataclasses import dataclass
from pathlib import Path

from app import config

TARGET_MIN, TARGET_MAX, OVERLAP = 300, 600, 50
META_KEYS = [
    "doc_id",
    "doc_type",
    "vendor_id",
    "channel_id",
    "date",
    "access_level",
    "title",
    "promo_id",
    "sku",
]


def index_dir() -> Path:
    p = config.data_dir() / "rag_index"
    p.mkdir(parents=True, exist_ok=True)
    return p


def parse_doc(text: str) -> tuple[dict, str]:
    meta = {}
    body = text
    if text.startswith("---"):
        _, fm, body = text.split("---", 2)
        for line in fm.strip().splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                v = v.strip()
                meta[k.strip()] = v if v else None
    return meta, body.strip()


def n_tokens(text: str) -> int:
    """Rough token count (about 0.75 words per token)."""
    return int(len(text.split()) * 1.33)


def _split_words(text: str, max_tokens: int, overlap: int) -> list[str]:
    words = text.split()
    size = int(max_tokens / 1.33)
    step = max(1, size - int(overlap / 1.33))
    return [
        " ".join(words[i : i + size])
        for i in range(0, max(1, len(words) - int(overlap / 1.33)), step)
    ]


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    section: str
    text: str
    meta: dict


def chunk_doc(meta: dict, body: str) -> list[Chunk]:
    title = meta.get("title") or meta["doc_id"]
    parts = re.split(r"^(#{1,3} .+)$", body, flags=re.M)
    sections: list[tuple[str, str]] = []
    current = "Introduction"
    for p in parts:
        if re.match(r"^#{1,3} ", p):
            current = p.lstrip("# ").strip()
        elif p.strip():
            sections.append((current, p.strip()))
    # Merge small sections until we reach the target size; split large ones.
    merged: list[tuple[str, str]] = []
    buf_head, buf = [], ""
    for head, text in sections:
        if n_tokens(text) > TARGET_MAX:
            if buf:
                merged.append((" / ".join(buf_head), buf))
                buf_head, buf = [], ""
            for piece in _split_words(text, TARGET_MAX, OVERLAP):
                merged.append((head, piece))
            continue
        if buf and n_tokens(buf + text) > TARGET_MAX:
            merged.append((" / ".join(buf_head), buf))
            # 50-token overlap: carry the tail of the previous chunk.
            tail = " ".join(buf.split()[-int(OVERLAP / 1.33) :])
            buf_head, buf = [], tail + "\n\n"
        buf_head.append(head)
        buf += f"## {head}\n{text}\n\n"
        if n_tokens(buf) >= TARGET_MIN:
            merged.append((" / ".join(buf_head), buf))
            tail = " ".join(buf.split()[-int(OVERLAP / 1.33) :])
            buf_head, buf = [], tail + "\n\n"
    if buf.strip() and buf_head:
        merged.append((" / ".join(buf_head), buf))
    out = []
    md = {k: (meta.get(k) or "") for k in META_KEYS}
    for i, (head, text) in enumerate(merged):
        out.append(
            Chunk(
                f"{meta['doc_id']}#{i}",
                meta["doc_id"],
                head,
                f"{title} > {head}\n\n{text.strip()}",
                {**md, "section": head},
            )
        )
    return out


def _collection(embedder_name: str):
    import chromadb
    from chromadb.config import Settings

    client = chromadb.PersistentClient(
        path=str(index_dir() / "chroma"), settings=Settings(anonymized_telemetry=False)
    )
    safe = re.sub(r"[^a-zA-Z0-9_-]", "_", embedder_name)[-50:]
    return client.get_or_create_collection(f"banana_docs_{safe}", metadata={"hnsw:space": "cosine"})


def ingest(docs_dir: Path | None = None, verbose: bool = True) -> dict:
    from copilot.models import get_embedder

    docs_dir = docs_dir or config.docs_dir()
    emb = get_embedder()
    col = _collection(emb.name)
    manifest_path = index_dir() / f"manifest_{re.sub(r'[^a-zA-Z0-9_-]', '_', emb.name)}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    seen, changed, all_chunks = set(), 0, []
    for path in sorted(docs_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        meta, body = parse_doc(text)
        doc_id = meta["doc_id"]
        seen.add(doc_id)
        h = hashlib.sha256(text.encode()).hexdigest()
        chunks = chunk_doc(meta, body)
        all_chunks.extend(chunks)
        if manifest.get(doc_id) == h:
            continue
        changed += 1
        col.delete(where={"doc_id": doc_id})
        col.add(
            ids=[c.chunk_id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[c.meta for c in chunks],
            embeddings=emb.encode([c.text for c in chunks]).tolist(),
        )
        manifest[doc_id] = h
    for gone in set(manifest) - seen:
        col.delete(where={"doc_id": gone})
        manifest.pop(gone)
    manifest_path.write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    # BM25 is cheap: rebuild it every time from all chunks.
    with (index_dir() / "bm25.pkl").open("wb") as f:
        pickle.dump([c.__dict__ for c in all_chunks], f)
    stats = {
        "documents": len(seen),
        "re_indexed": changed,
        "chunks": len(all_chunks),
        "embedder": emb.name,
    }
    if verbose:
        print(f"RAG index: {stats}")
    return stats


if __name__ == "__main__":
    ingest()
