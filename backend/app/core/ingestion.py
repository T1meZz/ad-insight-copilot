"""File parsing, column mapping and data-quality validation.

Pipeline: raw bytes -> DataFrame -> mapping (auto-suggested or user-provided)
-> standardized frame + quality report. Rows with blocking problems are dropped
and counted; suspicious-but-plausible rows are kept and reported as warnings.
"""
from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

from app.config import get_settings

MAX_COLS = 200
SUPPORTED_EXT = (".csv", ".xlsx", ".xls")

VOLUME_COLS = ["impressions", "clicks", "conversions"]
MONEY_COLS = ["spend", "revenue"]
NUMERIC_COLS = VOLUME_COLS + MONEY_COLS
DIMENSION_COLS = ["ad_group", "channel", "objective", "region", "device", "creative_id"]
STANDARD_COLS = ["date", "campaign_id", "campaign_name", *NUMERIC_COLS, *DIMENSION_COLS]

# A campaign identifier (id or name) is required, plus these.
REQUIRED = ["date", "impressions", "clicks", "spend", "conversions"]

ALIASES: dict[str, list[str]] = {
    "date": ["date", "day", "report_date", "stat_date", "reporting_date", "date_start"],
    "campaign_id": ["campaign_id", "campaignid", "cid", "campaign_key"],
    "campaign_name": ["campaign_name", "campaign", "campaignname", "campaign_title"],
    "impressions": ["impressions", "impr", "imps", "impression", "impressions_count"],
    "clicks": ["clicks", "click", "link_clicks", "clicks_all"],
    "spend": ["spend", "cost", "amount_spent", "spend_usd", "cost_usd", "media_cost", "spent"],
    "conversions": ["conversions", "conv", "convs", "conversion", "purchases", "results", "leads"],
    "revenue": ["revenue", "conversion_value", "purchase_value", "conv_value", "sales", "gmv", "revenue_usd"],
    "ad_group": ["ad_group", "adgroup", "ad_set", "adset", "ad_group_name", "adset_name", "ad_set_name"],
    "channel": ["channel", "placement", "network", "media_type"],
    "objective": ["objective", "campaign_objective", "goal"],
    "region": ["region", "country", "geo", "market"],
    "device": ["device", "device_type", "platform_device"],
    "creative_id": ["creative_id", "creative", "ad_id", "ad_name"],
}


class IngestionError(ValueError):
    """Blocking problem: the file cannot be loaded at all."""

    def __init__(self, message: str, payload: dict[str, Any] | None = None):
        super().__init__(message)
        self.payload = payload or {}


@dataclass
class Issue:
    code: str
    message: str
    count: int
    sample_rows: list[int] = field(default_factory=list)  # 1-based data rows (header excluded)

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "count": self.count, "sample_rows": self.sample_rows}


@dataclass
class IngestResult:
    frame: pd.DataFrame
    mapping: dict[str, str | None]
    report: dict[str, Any]


# ------------------------------------------------------------------ parsing
def normalize_header(name: Any) -> str:
    s = str(name).strip().lower()
    s = re.sub(r"\(.*?\)", "", s)  # "Spend (USD)" -> "spend "
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def check_size(rows: int, cols: int) -> None:
    limit = get_settings().upload_max_rows
    if rows > limit:
        raise IngestionError(f"File has {rows:,} rows; the limit is {limit:,}.")
    if cols > MAX_COLS:
        raise IngestionError(f"File has {cols:,} columns; the limit is {MAX_COLS}.")


def check_scope(dates: pd.Series, campaigns: int = 1) -> None:
    """Analysis time grows with days and campaigns. Unlimited unless configured."""
    lim = get_settings()
    if lim.upload_max_campaigns and campaigns > lim.upload_max_campaigns:
        raise IngestionError(f"File has {campaigns:,} campaigns; the limit is {lim.upload_max_campaigns}.")
    if lim.upload_max_span_days and len(dates):
        span = (max(dates) - min(dates)).days + 1
        if span > lim.upload_max_span_days:
            raise IngestionError(f"The dates cover {span:,} days; the limit is {lim.upload_max_span_days}. Check for wrong years.")


# the words pandas reads as "no value"
_NA = {"", "#N/A", "#N/A N/A", "#NA", "-1.#IND", "-1.#QNAN", "-NaN", "-nan", "1.#IND", "1.#QNAN", "<NA>", "N/A", "NA", "NULL", "NaN", "None", "n/a", "nan", "null"}


def _read_csv(text: str) -> pd.DataFrame:
    """Row by row with fixed width. pandas guesses the shape of a file, and malformed ones can make it use
    gigabytes or never finish."""
    limit = get_settings().upload_max_rows
    first = next((x for x in io.StringIO(text, newline=None) if x.strip()), "")
    reader = csv.reader(io.StringIO(text, newline=None), delimiter=max(",;\t|", key=first.count))
    head: list[str] = []
    rows: list[list[str | None]] = []
    try:
        for r in reader:
            if not r or (len(r) == 1 and not r[0].strip()):
                continue
            if not head:
                if len(r) > MAX_COLS:
                    raise IngestionError(f"File has {len(r):,} columns; the limit is {MAX_COLS}.")
                for i, c in enumerate(r):
                    name = c or f"Unnamed: {i}"
                    n = sum(h == name or h.startswith(f"{name}.") for h in head)
                    head.append(f"{name}.{n}" if name in head else name)
                continue
            if len(r) > len(head) and any(c.strip() for c in r[len(head):]):
                raise IngestionError(f"Line {reader.line_num:,} has more values than the header. Put quotes around values that contain the separator.")
            if len(rows) >= limit:
                raise IngestionError(f"File has too many rows; the limit is {limit:,}.")
            rows.append([None if c in _NA else c for c in r[:len(head)]] + [None] * (len(head) - len(r)))
    except csv.Error as exc:
        raise IngestionError(f"Could not parse the file: {exc}") from exc
    return pd.DataFrame(rows, columns=head, dtype=object)


def read_table(content: bytes, filename: str) -> pd.DataFrame:
    if not content:
        raise IngestionError("The file is empty.")
    lim = get_settings()
    if len(content) > lim.upload_max_mb * 1024 * 1024:
        raise IngestionError(f"File is larger than {lim.upload_max_mb} MB.")
    name = filename.lower()
    if not name.endswith(SUPPORTED_EXT):
        raise IngestionError("Unsupported file type. Upload a .csv or .xlsx file.")
    if not lim.upload_excel and not name.endswith(".csv"):
        raise IngestionError("Excel files are not accepted here. Save the sheet as CSV and upload that.")

    try:
        if name.endswith(".csv"):
            df = None
            for enc in ("utf-8-sig", "cp1252", "latin-1"):
                try:
                    df = _read_csv(content.decode(enc))
                    break
                except UnicodeDecodeError:
                    continue
            if df is None:  # pragma: no cover - latin-1 decodes any byte sequence
                raise IngestionError("Could not decode the CSV file.")
        else:
            df = pd.read_excel(io.BytesIO(content), dtype=str, sheet_name=0)
    except IngestionError:
        raise
    except Exception as exc:  # noqa: BLE001 - surface parser errors to user
        raise IngestionError(f"Could not parse the file: {exc}") from exc

    df = df.dropna(how="all")
    if df.empty:
        raise IngestionError("The file has a header but no data rows.")
    check_size(len(df), len(df.columns))
    return df.reset_index(drop=True)


# ------------------------------------------------------------------ mapping
def suggest_mapping(columns: list[str]) -> dict[str, str | None]:
    """Map each standard column to a source column using normalized aliases."""
    norm = {normalize_header(c): c for c in columns}
    mapping: dict[str, str | None] = {}
    used: set[str] = set()
    for std in STANDARD_COLS:
        mapping[std] = None
        for alias in ALIASES[std]:
            src = norm.get(alias)
            if src is not None and src not in used:
                mapping[std] = src
                used.add(src)
                break
    return mapping


def missing_required(mapping: dict[str, str | None]) -> list[str]:
    missing = [c for c in REQUIRED if not mapping.get(c)]
    if not mapping.get("campaign_id") and not mapping.get("campaign_name"):
        missing.append("campaign_id or campaign_name")
    return missing


# ------------------------------------------------------------------ cleaning
_NUM_STRIP = re.compile(r"[,\s$€£¥%]")


def _to_number(s: pd.Series) -> pd.Series:
    cleaned = s.astype("string").str.replace(_NUM_STRIP, "", regex=True)
    cleaned = cleaned.replace({"": pd.NA, "-": pd.NA, "nan": pd.NA, "None": pd.NA})
    return pd.to_numeric(cleaned, errors="coerce")


def _rows(mask: pd.Series, limit: int = 5) -> list[int]:
    """1-based data-row numbers (index labels are preserved from the raw frame)."""
    return [int(i) + 1 for i in mask[mask].index[:limit]]


def standardize(raw: pd.DataFrame, mapping: dict[str, str | None]) -> IngestResult:
    unknown = [src for src in mapping.values() if src and src not in raw.columns]
    if unknown:
        raise IngestionError(f"Mapped columns not found in file: {', '.join(unknown)}")
    missing = missing_required(mapping)
    if missing:
        raise IngestionError(
            f"Missing required columns: {', '.join(missing)}",
            {"missing": missing, "columns": list(map(str, raw.columns)), "suggested_mapping": suggest_mapping(list(raw.columns))},
        )

    errors: list[Issue] = []
    warnings: list[Issue] = []
    n_total = len(raw)
    out = pd.DataFrame(index=raw.index)

    # identifiers
    cid_src, cname_src = mapping.get("campaign_id"), mapping.get("campaign_name")
    out["campaign_id"] = raw[cid_src].astype("string").str.strip() if cid_src else None
    out["campaign_name"] = raw[cname_src].astype("string").str.strip() if cname_src else None
    if not cid_src:
        out["campaign_id"] = out["campaign_name"]
        warnings.append(Issue("campaign_id_derived", "No campaign_id column; campaign_name is used as the identifier.", n_total))
    if not cname_src:
        out["campaign_name"] = out["campaign_id"]

    # date
    out["date"] = pd.to_datetime(raw[mapping["date"]], errors="coerce", format="mixed").dt.date

    # numerics
    has_revenue = bool(mapping.get("revenue"))
    for col in NUMERIC_COLS:
        src = mapping.get(col)
        out[col] = _to_number(raw[src]) if src else np.nan

    # dimensions
    for col in DIMENSION_COLS:
        src = mapping.get(col)
        out[col] = raw[src].astype("string").str.strip().replace({"": pd.NA}) if src else pd.NA

    # ---- blocking row checks
    drop = pd.Series(False, index=out.index)

    bad_id = out["campaign_id"].isna() | (out["campaign_id"].astype("string").str.len() == 0)
    if bad_id.any():
        errors.append(Issue("missing_campaign", "Rows without a campaign identifier were dropped.", int(bad_id.sum()), _rows(bad_id)))
        drop |= bad_id

    bad_date = out["date"].isna()
    if bad_date.any():
        errors.append(Issue("invalid_date", "Rows with an unparseable date were dropped.", int(bad_date.sum()), _rows(bad_date)))
        drop |= bad_date

    required_num = ["impressions", "clicks", "spend", "conversions"]
    bad_num = out[required_num].isna().any(axis=1)
    if bad_num.any():
        errors.append(Issue("invalid_number", "Rows with missing or non-numeric metric values were dropped.", int(bad_num.sum()), _rows(bad_num)))
        drop |= bad_num

    negative = (out[NUMERIC_COLS].fillna(0) < 0).any(axis=1)
    if negative.any():
        errors.append(Issue("negative_value", "Rows with negative metric values were dropped.", int(negative.sum()), _rows(negative)))
        drop |= negative

    non_integer = ~drop & (out[VOLUME_COLS].fillna(0) % 1 != 0).any(axis=1)
    if non_integer.any():
        warnings.append(Issue("non_integer_volume", "Fractional impressions/clicks/conversions were rounded.", int(non_integer.sum()), _rows(non_integer)))

    out = out[~drop].copy()
    if out.empty:
        raise IngestionError(
            "No valid rows remain after validation.",
            {"errors": [e.as_dict() for e in errors]},
        )
    for col in VOLUME_COLS:
        out[col] = out[col].round().astype("int64")
    out["spend"] = out["spend"].astype(float)
    out["revenue"] = out["revenue"].astype(float) if has_revenue else np.nan

    # ---- non-blocking checks (rows kept)
    def warn(code: str, msg: str, mask: pd.Series) -> None:
        if mask.any():
            warnings.append(Issue(code, msg, int(mask.sum()), _rows(mask)))

    warn("clicks_gt_impressions", "Clicks exceed impressions (CTR > 100%).", out["clicks"] > out["impressions"])
    warn("conversions_gt_clicks", "Conversions exceed clicks (may include view-through conversions).", out["conversions"] > out["clicks"])
    warn("spend_without_delivery", "Spend recorded with zero impressions.", (out["spend"] > 0) & (out["impressions"] == 0))
    if has_revenue:
        warn("missing_revenue", "Revenue is blank on some rows; treated as unknown, not zero.", out["revenue"].isna())
    else:
        warnings.append(Issue("no_revenue_column", "No revenue column; ROAS will be unavailable.", len(out)))

    key = ["date", "campaign_id", *[c for c in DIMENSION_COLS if mapping.get(c)]]
    dup = out.duplicated(subset=key, keep=False)
    warn("duplicate_rows", "Rows share the same date, campaign and dimensions; they are summed in analysis.", dup)

    dates = pd.to_datetime(pd.Series(out["date"].unique())).sort_values()
    full = pd.date_range(dates.min(), dates.max(), freq="D")
    gaps = len(full) - len(dates)
    if gaps > 0:
        missing_days = sorted(set(full.date) - set(dates.dt.date))
        warnings.append(Issue("date_gaps", f"{gaps} calendar day(s) have no data, e.g. {missing_days[0].isoformat()}.", gaps))

    report = {
        "rows_total": n_total,
        "rows_loaded": int(len(out)),
        "rows_dropped": int(n_total - len(out)),
        "errors": [e.as_dict() for e in errors],
        "warnings": [w.as_dict() for w in warnings],
        "has_revenue": has_revenue,
        "date_min": min(out["date"]).isoformat(),
        "date_max": max(out["date"]).isoformat(),
        "campaign_count": int(out["campaign_id"].nunique()),
        "dimensions": [c for c in DIMENSION_COLS if mapping.get(c)],
    }
    out = out[STANDARD_COLS].reset_index(drop=True)
    return IngestResult(frame=out, mapping=mapping, report=report)


def ingest(content: bytes, filename: str, mapping: dict[str, str | None] | None = None) -> IngestResult:
    raw = read_table(content, filename)
    if mapping is None:
        mapping = suggest_mapping(list(raw.columns))
    else:
        mapping = {std: (mapping.get(std) or None) for std in STANDARD_COLS}
    return standardize(raw, mapping)


def preview(content: bytes, filename: str, n: int = 5) -> dict[str, Any]:
    raw = read_table(content, filename)
    mapping = suggest_mapping(list(raw.columns))
    return {
        "columns": list(map(str, raw.columns)),
        "row_count": len(raw),
        "suggested_mapping": mapping,
        "missing_required": missing_required(mapping),
        "sample": raw.head(n).fillna("").to_dict(orient="records"),
    }
