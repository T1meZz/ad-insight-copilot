import time
from datetime import datetime

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai import rag
from app.config import get_settings
from app.db.models import KBChunk, KBDocument
from app.db.session import get_db

router = APIRouter(prefix="/kb", tags=["knowledge base"])
MAX_UPLOAD = 1024 * 1024


class DocOut(BaseModel):
    id: int
    title: str
    doc_type: str
    source: str
    is_fictional: bool
    file_name: str | None
    tags: list[str] | None
    chunk_count: int
    created_at: datetime


class DocDetail(DocOut):
    content: str | None


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    k: int = Field(default=5, ge=1, le=20)
    doc_types: list[str] | None = None


def _unavailable(e: Exception) -> HTTPException:
    return HTTPException(503, detail=f"Knowledge base search is unavailable: {e}")


@router.get("/status")
def kb_status(db: Session = Depends(get_db)):
    s = get_settings()
    docs = db.scalar(select(func.count(KBDocument.id))) or 0
    chunks = db.scalar(select(func.count(KBChunk.id))) or 0
    try:
        emb = rag.get_embedder().name
        indexed = rag.get_collection().count()
        ok, err = True, None
    except Exception as e:  # noqa: BLE001
        emb, indexed, ok, err = None, 0, False, str(e)
    return {"embedding_provider": s.embedding_provider, "embedding_model": emb, "documents": docs, "chunks": chunks,
            "indexed_chunks": indexed, "available": ok, "error": err}


@router.get("/documents", response_model=list[DocOut])
def list_documents(doc_type: str | None = None, db: Session = Depends(get_db)):
    stmt = select(KBDocument).order_by(KBDocument.doc_type, KBDocument.title)
    if doc_type:
        stmt = stmt.where(KBDocument.doc_type == doc_type)
    return db.scalars(stmt).all()


@router.get("/documents/{doc_id}", response_model=DocDetail)
def get_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.get(KBDocument, doc_id)
    if not doc:
        raise HTTPException(404, detail="Document not found")
    return doc


@router.post("/documents", response_model=DocOut, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    title: str | None = Form(None),
    doc_type: str = Form("custom"),
    is_fictional: bool = Form(False),
    db: Session = Depends(get_db),
):
    name = file.filename or "document.md"
    if not name.lower().endswith((".md", ".txt", ".markdown")):
        raise HTTPException(422, detail="Upload a .md or .txt file.")
    raw = await file.read(MAX_UPLOAD + 1)
    if len(raw) > MAX_UPLOAD:
        raise HTTPException(422, detail="File is larger than 1 MB.")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise HTTPException(422, detail="File must be UTF-8 text.") from e
    if not text.strip():
        raise HTTPException(422, detail="File is empty.")
    if doc_type not in rag.DOC_TYPES:
        raise HTTPException(422, detail=f"doc_type must be one of {list(rag.DOC_TYPES)}")
    try:
        return rag.add_document(db, title=title or name.rsplit(".", 1)[0], text=text, doc_type=doc_type,
                                source="upload", is_fictional=is_fictional, file_name=name)
    except rag.KBUnavailable as e:
        db.rollback()
        raise _unavailable(e) from e


@router.delete("/documents/{doc_id}", status_code=204)
def delete_document(doc_id: int, db: Session = Depends(get_db)):
    doc = db.get(KBDocument, doc_id)
    if not doc:
        raise HTTPException(404, detail="Document not found")
    if doc.source == "builtin":
        raise HTTPException(403, detail="Built-in documents cannot be deleted. Edit data/kb/ instead.")
    rag.delete_document(db, doc)


@router.post("/search")
def search_kb(body: SearchIn):
    t0 = time.perf_counter()
    try:
        hits = rag.search(body.query, k=body.k, doc_types=body.doc_types)
    except rag.KBUnavailable as e:
        raise _unavailable(e) from e
    return {"query": body.query, "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "embedding_model": rag.get_embedder().name, "hits": [h.as_dict() for h in hits]}
