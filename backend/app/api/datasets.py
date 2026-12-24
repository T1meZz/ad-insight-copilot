import json

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core import ingestion
from app.core.datasets import load_demo, save_dataset
from app.db.models import Dataset
from app.db.session import get_db
from app.schemas.datasets import DatasetOut, DemoLoadOut, PreviewOut

router = APIRouter(prefix="/datasets", tags=["datasets"])


def _ingestion_http_error(exc: ingestion.IngestionError) -> HTTPException:
    return HTTPException(status_code=422, detail={"message": str(exc), **exc.payload})


def _read(file: UploadFile) -> bytes:
    return file.file.read(get_settings().upload_max_mb * 1024 * 1024 + 1)


@router.post("/demo", response_model=DemoLoadOut)
def load_demo_dataset(force_new: bool = False, db: Session = Depends(get_db)):
    ds, created = load_demo(db, force_new=force_new)
    return {"dataset": ds, "created": created}


@router.post("/preview", response_model=PreviewOut)
def preview_upload(file: UploadFile = File(...)):
    try:
        return ingestion.preview(_read(file), file.filename or "")
    except ingestion.IngestionError as exc:
        raise _ingestion_http_error(exc) from exc


@router.post("/upload", response_model=DatasetOut, status_code=201)
def upload_dataset(
    file: UploadFile = File(...),
    name: str | None = Form(None),
    mapping: str | None = Form(None, description="JSON object: standard column -> source column"),
    db: Session = Depends(get_db),
):
    parsed_mapping = None
    if mapping:
        try:
            parsed_mapping = json.loads(mapping)
            if not isinstance(parsed_mapping, dict):
                raise ValueError
        except ValueError as exc:
            raise HTTPException(422, detail={"message": "mapping must be a JSON object"}) from exc
    filename = file.filename or "upload"
    try:
        result = ingestion.ingest(_read(file), filename, parsed_mapping)
    except ingestion.IngestionError as exc:
        raise _ingestion_http_error(exc) from exc
    try:
        return save_dataset(db, result, name=name or filename.rsplit(".", 1)[0], source_type="upload",
                            is_synthetic=False, file_name=filename)
    except ingestion.IngestionError as exc:
        raise _ingestion_http_error(exc) from exc


@router.get("", response_model=list[DatasetOut])
def list_datasets(db: Session = Depends(get_db)):
    return db.scalars(select(Dataset).order_by(Dataset.id.desc())).all()


def get_dataset_or_404(db: Session, dataset_id: int) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if not ds:
        raise HTTPException(404, detail="Dataset not found")
    return ds


@router.get("/{dataset_id}", response_model=DatasetOut)
def get_dataset(dataset_id: int, db: Session = Depends(get_db)):
    return get_dataset_or_404(db, dataset_id)


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: int, db: Session = Depends(get_db)):
    db.delete(get_dataset_or_404(db, dataset_id))
    db.commit()
