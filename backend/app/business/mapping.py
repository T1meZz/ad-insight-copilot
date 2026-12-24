"""Source columns -> standard fields. Suggestions are deterministic; the user confirms; code validates."""
from __future__ import annotations

import json
import re
from typing import Any

import pandas as pd
from pydantic import BaseModel

from app.business.profiles import BusinessProfile
from app.core.ingestion import MAX_COLS, IngestionError, _to_number, check_scope, check_size, read_table

DIMENSIONS = ["ad_group", "device", "audience", "geo", "arm", "channel", "creative"]
ALIASES: dict[str, list[str]] = {
    "date": ["date", "day", "stat_date", "report_date"], "ad_group": ["ad_group", "adgroup", "ad_set", "adset", "ad_set_name", "line_item"],
    "device": ["device", "device_type"], "audience": ["audience", "audience_segment", "targeting"], "geo": ["geo", "region", "country", "market"],
    "arm": ["arm", "variant", "test_group", "experiment_group"], "channel": ["channel", "placement"], "creative": ["creative", "creative_id"],
    "impressions": ["impressions", "impr", "imps"], "clicks": ["clicks", "link_clicks"], "spend": ["spend", "cost", "amount_spent", "media_cost"],
    "add_to_cart": ["add_to_cart", "adds_to_cart", "atc", "carts"], "orders": ["orders", "checkouts"], "conversions": ["conversions", "conv", "purchases", "payments"],
    "revenue": ["revenue", "gmv", "conversion_value", "purchase_value"], "installs": ["installs", "app_installs"], "activations": ["activations", "registrations"],
    "retained_d1": ["retained_d1", "d1_users"], "retained_d7": ["retained_d7", "d7_users"], "retained_d30": ["retained_d30", "d30_users"],
    "payers": ["payers", "paying_users"], "leads": ["leads", "form_submits"], "qualified_leads": ["qualified_leads", "sql", "mql"],
    "contracts": ["contracts", "closed_won", "deals"], "reach": ["reach", "unique_users"], "video_views": ["video_views", "completed_views", "thruplays"],
    "engagements": ["engagements", "interactions"],
}
# Looks similar, means something else. Mapping these would silently change a metric's definition.
INCOMPATIBLE: dict[str, dict[str, str]] = {
    "clicks": {"clicks_all": "counts likes, profile taps and other non-link clicks", "all_clicks": "counts non-link clicks",
               "unique_clicks": "counts people, not clicks", "outbound_ctr": "is a rate, not a count"},
    "conversions": {"view_through_conversions": "are not click-attributed", "conversions_view_through": "are not click-attributed", "all_conversions": "include secondary events",
                    "conversion_rate": "is a rate, not a count", "cvr": "is a rate, not a count", "installs": "are app installs, not payments"},
    "impressions": {"reach": "counts people, not impressions", "viewable_impressions": "exclude non-viewable delivery"},
    "revenue": {"predicted_ltv": "is a forecast, not revenue", "aov": "is an average, not a total", "roas": "is a ratio"},
    "leads": {"qualified_leads": "are a later funnel stage"}, "installs": {"clicks_to_store": "are store visits"},
    "spend": {"budget": "is a limit, not money spent", "cpm": "is a price", "cpc": "is a price"},
}


def normalize_header(name: Any) -> str:
    """Unlike the V1 helper this keeps qualifiers: 'Clicks (all)' must not become 'clicks'. Only currency codes are dropped."""
    s = re.sub(r"\((?:usd|eur|gbp|cny|jpy|aud|cad)\)", "", str(name).strip().lower())
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


class MappingMeta(BaseModel):
    currency: str | None = None
    fx_rate_to_profile: float | None = None
    timezone: str | None = None
    attribution_window: str | None = None
    time_grain: str = "day"
    click_type: str = "link"


def read_any(content: bytes, filename: str) -> pd.DataFrame:
    if not filename.lower().endswith(".json"):
        return read_table(content, filename)
    try:
        data = json.loads(content.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as e:
        raise IngestionError(f"Could not parse the JSON file: {e}") from e
    return frame_from_records(data)


def frame_from_records(data: Any) -> pd.DataFrame:
    """A list of rows, or an API response that wraps one in data / rows / results."""
    if isinstance(data, dict):
        data = next((data[k] for k in ("data", "rows", "results") if isinstance(data.get(k), list)), None)
    if not isinstance(data, list) or not data or not all(isinstance(r, dict) for r in data):
        raise IngestionError("Expected a non-empty list of records.")
    # Count before building the table: rows that each bring new keys would make it rows x rows large.
    keys: set[str] = set()

    def walk(row: dict[str, Any], prefix: str = "", depth: int = 0) -> None:
        for k, v in row.items():
            if isinstance(v, dict) and depth < 5:
                walk(v, f"{prefix}{k}.", depth + 1)
            else:
                keys.add(f"{prefix}{k}")

    for r in data:
        walk(r)
        if len(keys) > MAX_COLS:
            break
    check_size(len(data), len(keys))
    return pd.json_normalize(data, max_level=5).astype(object)


def targets(profile: BusinessProfile) -> list[str]:
    return ["date", *DIMENSIONS, *profile.fields]


def suggest(columns: list[str], profile: BusinessProfile) -> dict[str, str | None]:
    norm = {normalize_header(c): c for c in columns}
    used: set[str] = set()
    out: dict[str, str | None] = {}
    for t in targets(profile):
        hit = next((norm[a] for a in ALIASES.get(t, [t]) if a in norm and norm[a] not in used), None)
        out[t] = hit
        if hit:
            used.add(hit)
    return out


def validate(mapping: dict[str, str | None], columns: list[str], profile: BusinessProfile, meta: MappingMeta) -> list[dict[str, str]]:
    """Blocking problems. An empty list means the mapping is safe to apply."""
    errs: list[dict[str, str]] = []
    valid = set(targets(profile))
    used: dict[str, str] = {}
    for t, src in mapping.items():
        if not src:
            continue
        if t not in valid:
            errs.append({"field": t, "message": f"'{t}' is not a field of this business profile."})
        if src not in columns:
            errs.append({"field": t, "message": f"Column '{src}' is not in the file."})
        if src in used:
            errs.append({"field": t, "message": f"Column '{src}' is already mapped to '{used[src]}'."})
        used[src] = t
        why = INCOMPATIBLE.get(t, {}).get(normalize_header(src))
        if why:
            errs.append({"field": t, "message": f"'{src}' cannot be used as {t}: these {why}." if not why.startswith("is") else f"'{src}' cannot be used as {t}: it {why}."})
    for req in ("date", "impressions", "spend"):
        if not mapping.get(req):
            errs.append({"field": req, "message": f"'{req}' is required."})
    if meta.currency and meta.currency != profile.currency and not meta.fx_rate_to_profile:
        errs.append({"field": "currency", "message": f"File is in {meta.currency}, profile uses {profile.currency}. Provide an exchange rate."})
    if meta.fx_rate_to_profile is not None and meta.fx_rate_to_profile <= 0:
        errs.append({"field": "currency", "message": "The exchange rate must be positive."})
    if meta.time_grain != "day":
        errs.append({"field": "date", "message": "Only daily data is supported."})
    if meta.timezone and meta.timezone != profile.timezone:
        errs.append({"field": "date", "message": f"Daily rows in {meta.timezone} cannot be converted to {profile.timezone}. Export in {profile.timezone} or change the profile."})
    if meta.attribution_window and meta.attribution_window != profile.attribution_window:
        errs.append({"field": "conversions", "message": f"Attribution window {meta.attribution_window} differs from the profile's {profile.attribution_window}."})
    if meta.click_type != "link" and mapping.get("clicks"):
        errs.append({"field": "clicks", "message": "This profile defines clicks as link clicks."})
    return errs


def apply(raw: pd.DataFrame, mapping: dict[str, str | None], profile: BusinessProfile, meta: MappingMeta) -> tuple[pd.DataFrame, dict[str, Any]]:
    errs = validate(mapping, list(raw.columns), profile, meta)
    if errs:
        raise IngestionError("The mapping has problems.", {"mapping_errors": errs})
    out = pd.DataFrame(index=raw.index)
    out["date"] = pd.to_datetime(raw[mapping["date"]], errors="coerce", format="mixed").dt.date
    for d in DIMENSIONS:
        if mapping.get(d):
            out[d] = raw[mapping[d]].astype("string").str.strip()
    fields = [f for f in profile.fields if mapping.get(f)]
    for f in fields:
        out[f] = _to_number(raw[mapping[f]].astype("string"))
    issues: list[dict[str, Any]] = []

    def note(code: str, mask: pd.Series, msg: str, dropped: bool) -> None:
        if mask.any():
            issues.append({"code": code, "count": int(mask.sum()), "message": msg, "dropped": dropped})

    bad_date, bad_num = out["date"].isna(), out[["impressions", "spend"]].isna().any(axis=1)
    neg = (out[fields].fillna(0) < 0).any(axis=1)
    note("invalid_date", bad_date, "Unreadable date", True)
    note("invalid_number", bad_num, "Missing or non-numeric impressions or spend", True)
    note("negative_value", neg, "Negative value", True)
    out = out[~(bad_date | bad_num | neg)]
    dims = [d for d in DIMENSIONS if d in out.columns]
    exact = out.duplicated(keep="first")
    note("duplicate_row", exact, "Exact duplicate row", True)
    out = out[~exact]
    note("repeated_key", out.duplicated(["date", *dims], keep=False), "Same date and dimensions, different values; rows are summed", False)
    funnel = [s.field for s in profile.funnel if s.field in fields]
    for a, b in zip(funnel, funnel[1:]):
        note(f"{b}_gt_{a}", out[b].fillna(0) > out[a].fillna(float("inf")), f"{b} exceeds {a}", False)
    for f in fields:
        note(f"missing_{f}", out[f].isna(), f"Blank {f}; treated as unknown, not zero", False)
        pos = out[f].dropna()
        if len(pos) >= 20 and (pos > 0).any():
            q1, q3 = pos.quantile([0.25, 0.75])
            note(f"outlier_{f}", (out[f] > q3 + 10 * max(q3 - q1, 1e-9)).fillna(False), f"Extreme {f} value (more than 10 IQR above the third quartile)", False)
    if out.empty:
        raise IngestionError("No valid rows remain after validation.", {"issues": issues})
    check_scope(out["date"])
    if meta.fx_rate_to_profile:
        for f in ("spend", "revenue"):
            if f in out.columns:
                out[f] = out[f] * meta.fx_rate_to_profile
    return out.reset_index(drop=True), {"rows_total": len(raw), "rows_loaded": len(out), "issues": issues, "meta": meta.model_dump(),
                                         "date_min": str(min(out["date"])), "date_max": str(max(out["date"]))}


