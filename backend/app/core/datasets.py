"""Dataset persistence."""
from __future__ import annotations

import math

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.core import demo_data
from app.core.ingestion import IngestResult, check_scope, ingest
from app.db.models import AdRecord, Dataset

DEMO_NAME = "Synthetic Demo Dataset (fictional brands)"


def _none_if_nan(v):
    return None if v is None or (isinstance(v, float) and math.isnan(v)) else v


def save_dataset(db: Session, result: IngestResult, *, name: str, source_type: str,
                 is_synthetic: bool, file_name: str | None) -> Dataset:
    df = result.frame
    if source_type == "upload":
        check_scope(df["date"], df["campaign_id"].nunique())
    ds = Dataset(
        name=name, source_type=source_type, is_synthetic=is_synthetic, file_name=file_name,
        row_count=len(df), date_min=min(df["date"]), date_max=max(df["date"]),
        column_mapping=result.mapping, quality_report=result.report,
    )
    db.add(ds)
    db.flush()
    records = df.astype(object).where(df.notna(), None).to_dict(orient="records")
    for r in records:
        r["dataset_id"] = ds.id
        r["revenue"] = _none_if_nan(r["revenue"])
    db.execute(insert(AdRecord), records)
    db.commit()
    db.refresh(ds)
    from app.core.anomaly_service import run_detection  # local import: avoid cycle

    run_detection(db, ds.id)
    return ds


def load_demo(db: Session, force_new: bool = False) -> tuple[Dataset, bool]:
    """Returns (dataset, created). Reuses the existing demo dataset unless force_new."""
    if not force_new:
        existing = db.scalars(select(Dataset).where(Dataset.source_type == "synthetic").order_by(Dataset.id.desc())).first()
        if existing:
            return existing, False
    path = demo_data.ensure_demo_files()
    result = ingest(path.read_bytes(), path.name)
    result.report["disclaimer"] = demo_data.DISCLAIMER
    return save_dataset(db, result, name=DEMO_NAME, source_type="synthetic", is_synthetic=True, file_name=path.name), True
