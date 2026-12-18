from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class DatasetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    source_type: str
    is_synthetic: bool
    file_name: str | None
    row_count: int
    date_min: date | None
    date_max: date | None
    column_mapping: dict[str, Any] | None
    quality_report: dict[str, Any] | None
    created_at: datetime


class DemoLoadOut(BaseModel):
    dataset: DatasetOut
    created: bool


class PreviewOut(BaseModel):
    columns: list[str]
    row_count: int
    suggested_mapping: dict[str, str | None]
    missing_required: list[str]
    sample: list[dict[str, Any]]
