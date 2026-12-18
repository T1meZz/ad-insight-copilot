"""Knowledge base: markdown ingestion, chunking, embeddings in ChromaDB, retrieval.

Embeddings are computed here and passed to Chroma explicitly, so the collection never
silently embeds with a different model. Each embedding provider gets its own collection.
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import KBChunk, KBDocument

log = logging.getLogger(__name__)
KB_DIR = Path(__file__).resolve().parents[2] / "data" / "kb"
DOC_TYPES = ("metric_definition", "strategy", "case_study", "custom")
DEFAULT_QUOTAS = {"metric_definition": 2, "strategy": 4, "case_study": 2, "custom": 2}
MAX_CHUNK_WORDS = 220
OVERLAP_WORDS = 30


class KBUnavailable(RuntimeError):
    """Embedding model or vector store could not be used (e.g. offline and model not cached)."""


# ------------------------------------------------------------------ embeddings
class HashEmbedder:
    """Dependency-free hashed bag-of-words (unigrams + bigrams), L2-normalized. For tests/offline only."""

    name = "hash-bow-512"
    dim = 512

    def __call__(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            toks = re.findall(r"[a-z0-9]+", t.lower())
            feats = toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]
            v = [0.0] * self.dim
            for f in feats:
                h = int(hashlib.md5(f.encode()).hexdigest(), 16)
                v[h % self.dim] += 1.0 if (h >> 9) & 1 else -1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class LocalEmbedder:
    """Chroma's default all-MiniLM-L6-v2 (ONNX). Downloads ~80 MB on first use, then runs offline."""

    name = "all-MiniLM-L6-v2"

    def __init__(self) -> None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        self._fn = DefaultEmbeddingFunction()

    def __call__(self, texts: list[str]) -> list[list[float]]:
        try:
            return [list(map(float, v)) for v in self._fn(texts)]
        except Exception as e:  # noqa: BLE001 - download/runtime failures surface as KBUnavailable
            raise KBUnavailable(f"Embedding model unavailable: {e}") from e


_lock = threading.Lock()
_embedder = None
_client = None


def get_embedder():
    global _embedder
    with _lock:
        if _embedder is None:
            _embedder = HashEmbedder() if get_settings().embedding_provider == "hash" else LocalEmbedder()
        return _embedder


def get_collection():
    global _client
    import chromadb

    s = get_settings()
    with _lock:
        if _client is None:
            Path(s.chroma_dir).mkdir(parents=True, exist_ok=True)
            _client = chromadb.PersistentClient(path=str(s.chroma_dir))
    emb = get_embedder()
    return _client.get_or_create_collection(
        name=f"kb_{re.sub(r'[^a-zA-Z0-9]', '_', emb.name)}", embedding_function=None,
        metadata={"hnsw:space": "cosine", "embedding_model": emb.name},
    )


def reset_clients() -> None:
    """For tests: forget cached client/embedder after settings change."""
    global _client, _embedder
    with _lock:
        _client, _embedder = None, None


# ------------------------------------------------------------------ parsing & chunking
def parse_markdown(text: str) -> tuple[dict[str, Any], str]:
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            meta = yaml.safe_load(parts[1]) or {}
            return (meta if isinstance(meta, dict) else {}), parts[2].lstrip()
    return {}, text


@dataclass
class Chunk:
    index: int
    section: str | None
    text: str


def _split_words(text: str, max_words: int, overlap: int) -> list[str]:
    words = text.split()
    if len(words) <= max_words:
        return [text.strip()]
    out, i = [], 0
    while i < len(words):
        out.append(" ".join(words[i:i + max_words]))
        if i + max_words >= len(words):
            break
        i += max_words - overlap
    return out


def chunk_markdown(body: str, title: str) -> list[Chunk]:
    """One chunk per '## ' section (split further if long). Each chunk is prefixed with the
    document title and section so it stays meaningful when retrieved on its own."""
    sections: list[tuple[str | None, str]] = []
    current_title, buf = None, []
    for line in body.splitlines():
        if line.startswith("## "):
            if "\n".join(buf).strip():
                sections.append((current_title, "\n".join(buf)))
            current_title, buf = line[3:].strip(), []
        elif line.startswith("# "):
            continue  # document title is already the prefix
        else:
            buf.append(line)
    if "\n".join(buf).strip():
        sections.append((current_title, "\n".join(buf)))
    chunks: list[Chunk] = []
    for sec, text in sections:
        for piece in _split_words(text.strip(), MAX_CHUNK_WORDS, OVERLAP_WORDS):
            prefix = f"{title} — {sec}" if sec else title
            chunks.append(Chunk(len(chunks), sec, f"{prefix}\n{piece}"))
    return chunks


# ------------------------------------------------------------------ indexing
def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _index_document(db: Session, doc: KBDocument, body: str) -> None:
    coll = get_collection()
    chunks = chunk_markdown(body, doc.title)
    if not chunks:
        doc.chunk_count = 0
        return
    vectors = get_embedder()([c.text for c in chunks])
    ids = [f"kb{doc.id}_{c.index}" for c in chunks]
    coll.upsert(
        ids=ids, embeddings=vectors, documents=[c.text for c in chunks],
        metadatas=[{"document_id": doc.id, "doc_type": doc.doc_type, "title": doc.title, "section": c.section or "",
                    "is_fictional": bool(doc.is_fictional), "chunk_index": c.index} for c in chunks],
    )
    for c, cid in zip(chunks, ids):
        db.add(KBChunk(document_id=doc.id, chunk_index=c.index, section=c.section, text=c.text, chroma_id=cid,
                       token_count=len(c.text.split())))
    doc.chunk_count = len(chunks)


def _remove_chunks(db: Session, doc: KBDocument) -> None:
    # Query by document_id: chunks are inserted by foreign key, so a loaded doc.chunks collection can be stale.
    from sqlalchemy import delete

    ids = list(db.scalars(select(KBChunk.chroma_id).where(KBChunk.document_id == doc.id)).all())
    if ids:
        get_collection().delete(ids=ids)
    db.execute(delete(KBChunk).where(KBChunk.document_id == doc.id))
    db.flush()
    db.expire(doc, ["chunks"])


def add_document(db: Session, *, title: str, text: str, doc_type: str = "custom", source: str = "upload",
                 is_fictional: bool = False, file_name: str | None = None, tags: list[str] | None = None) -> KBDocument:
    if doc_type not in DOC_TYPES:
        raise ValueError(f"doc_type must be one of {DOC_TYPES}")
    meta, body = parse_markdown(text)
    doc = KBDocument(title=title or meta.get("title") or (file_name or "Untitled"), doc_type=doc_type, source=source,
                     is_fictional=is_fictional, file_name=file_name, tags=tags or meta.get("tags") or [],
                     content=body, content_hash=_hash(text))
    db.add(doc)
    db.flush()
    _index_document(db, doc, body)
    db.commit()
    db.refresh(doc)
    return doc


def delete_document(db: Session, doc: KBDocument) -> None:
    _remove_chunks(db, doc)
    db.delete(doc)
    db.commit()


def sync_builtin(db: Session, kb_dir: Path = KB_DIR) -> dict[str, int]:
    """Make the index match data/kb/*.md: add new, re-index changed, drop removed.
    Also re-indexes everything if the vector collection lost its contents."""
    t0 = time.perf_counter()
    files = {p.name: p for p in sorted(kb_dir.glob("*.md")) if p.name.lower() != "readme.md"}
    existing = {d.file_name: d for d in db.scalars(select(KBDocument).where(KBDocument.source == "builtin")).all()}
    coll = get_collection()
    db_chunks = sum(d.chunk_count for d in existing.values())
    rebuild = coll.count() < db_chunks  # e.g. chroma dir deleted, or embedding provider switched
    stats = {"added": 0, "updated": 0, "removed": 0, "unchanged": 0}
    for name, doc in existing.items():
        if name not in files:
            delete_document(db, doc)
            stats["removed"] += 1
    for name, path in files.items():
        text = path.read_text(encoding="utf-8")
        meta, body = parse_markdown(text)
        h = _hash(text)
        doc = existing.get(name)
        if doc and doc.content_hash == h and not rebuild:
            stats["unchanged"] += 1
            continue
        fields = dict(title=meta.get("title", name), doc_type=meta.get("doc_type", "custom"),
                      is_fictional=bool(meta.get("fictional", False)), tags=meta.get("tags", []), content=body, content_hash=h)
        if doc:
            _remove_chunks(db, doc)
            for k, v in fields.items():
                setattr(doc, k, v)
            stats["updated"] += 1
        else:
            doc = KBDocument(source="builtin", file_name=name, **fields)
            db.add(doc)
            db.flush()
            stats["added"] += 1
        _index_document(db, doc, body)
        db.commit()
    stats["ms"] = round((time.perf_counter() - t0) * 1000)
    return stats


# ------------------------------------------------------------------ retrieval
@dataclass
class Hit:
    chunk_id: str
    document_id: int
    title: str
    doc_type: str
    section: str | None
    is_fictional: bool
    text: str
    score: float  # cosine similarity in [-1, 1]

    def as_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()


def search(query: str, k: int = 5, doc_types: list[str] | None = None) -> list[Hit]:
    if not query.strip():
        return []
    coll = get_collection()
    n = coll.count()
    if n == 0:
        return []
    where = {"doc_type": {"$in": doc_types}} if doc_types else None
    res = coll.query(query_embeddings=get_embedder()([query]), n_results=min(k, n), where=where,
                     include=["documents", "metadatas", "distances"])
    hits = []
    for cid, text, meta, dist in zip(res["ids"][0], res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hits.append(Hit(chunk_id=cid, document_id=int(meta["document_id"]), title=meta["title"], doc_type=meta["doc_type"],
                        section=meta.get("section") or None, is_fictional=bool(meta.get("is_fictional")), text=text,
                        score=round(1.0 - float(dist), 4)))
    return hits


def retrieve_with_quota(query: str, k: int = 5, quotas: dict[str, int] | None = None, pool: int = 15) -> list[Hit]:
    """Rank-ordered retrieval with per-type caps, so one document type cannot crowd out the others.
    At most one chunk per document."""
    quotas = quotas or DEFAULT_QUOTAS
    used: dict[str, int] = {}
    seen_docs: set[int] = set()
    out: list[Hit] = []
    for h in search(query, k=pool):
        if h.document_id in seen_docs or used.get(h.doc_type, 0) >= quotas.get(h.doc_type, 1):
            continue
        out.append(h)
        seen_docs.add(h.document_id)
        used[h.doc_type] = used.get(h.doc_type, 0) + 1
        if len(out) == k:
            break
    return out


_METRIC_WORDS = {
    "cpm": "CPM cost per thousand impressions", "ctr": "CTR click-through rate", "cvr": "CVR conversion rate",
    "cpc": "CPC cost per click", "cpa": "CPA cost per acquisition", "roas": "ROAS return on ad spend",
    "spend": "daily spend", "conversions": "conversions",
}
_TYPE_WORDS = {"level_shift": "sustained change", "spike": "one-day spike", "overpacing": "spend far above normal daily level",
               "zero_conversion": "zero conversions recorded while clicks continue"}


def build_anomaly_query(a: dict[str, Any], related: list[dict[str, Any]] | None = None) -> str:
    """Deterministic query from computed anomaly fields only (no free-form LLM rewriting)."""
    metric = _METRIC_WORDS.get(a["metric"], a["metric"])
    direction = "increased" if a["direction"] == "up" else "decreased"
    parts = [f"{metric} {direction}", _TYPE_WORDS.get(a["anomaly_type"], a["anomaly_type"])]
    for r in related or []:
        parts.append(f"{_METRIC_WORDS.get(r['metric'], r['metric'])} {'increased' if r['direction'] == 'up' else 'decreased'}")
    conc = [f"concentrated in {dim} {v['top_segment']}" for dim, v in (a.get("contributions") or {}).items() if v.get("concentrated")]
    parts.extend(conc or ["broad-based across segments"])
    return "; ".join(parts)
