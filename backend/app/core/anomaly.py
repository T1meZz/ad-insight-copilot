"""Deterministic anomaly detection on daily campaign series.

Detectors (all statistics computed here, never by an LLM):

A. Level shift  — a 7-day window vs the preceding 21-day baseline. Flags when the
   ratio-of-sums metric moved in the *bad* direction by >= min_rel AND a one-sided
   Mann-Whitney U test on daily values is significant (p < alpha). Using daily values
   (not pooled counts) respects real day-to-day variance instead of assuming a
   binomial process. Once flagged, the change point is located, the baseline is frozen
   at the change point, and the episode is extended while the 3-day rolling metric
   stays at least min_rel/2 worse than that frozen baseline.
B. Spike        — one-day robust z-score against a trailing 14-day median/MAD.
   Used for spend (=> "overpacing") and for large one-day ratio spikes.
C. Zero conversions — conversions == 0 on a day where the trailing CVR implies
   >= min_expected conversions (Poisson P(0) = e^-λ).

Only deteriorations are reported (CPA/CPC/CPM up; CTR/CVR/ROAS down; spend overpacing).
Detected anomalies on the same campaign with overlapping windows form one incident;
the most upstream driver metric (CPM → CTR → CVR → CPC/CPA/ROAS) is the incident's primary.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
from scipy import stats

from app.core.metrics import METRICS, safe_div

# metric -> (numerator, denominator, multiplier, bad direction)
RATIO_METRICS: dict[str, tuple[str, str, float, str]] = {
    "cpm": ("spend", "impressions", 1000.0, "up"),
    "ctr": ("clicks", "impressions", 1.0, "down"),
    "cvr": ("conversions", "clicks", 1.0, "down"),
    "cpc": ("spend", "clicks", 1.0, "up"),
    "cpa": ("spend", "conversions", 1.0, "up"),
    "roas": ("revenue", "spend", 1.0, "down"),
}
# Upstream drivers first: used to pick an incident's primary metric.
FUNNEL_ORDER = ["zero_conversion", "spend", "cpm", "ctr", "cvr", "cpc", "cpa", "roas"]
VOLUMES = ["impressions", "clicks", "conversions", "spend", "revenue"]
ROOT_CAUSE_DIMENSIONS = ["device", "ad_group", "region", "channel"]
CONCENTRATION_MIN_SHARE = 0.70   # top segment explains >= 70% of the change ...
CONCENTRATION_MIN_EXCESS = 0.15  # ... and >= 15 pts more than its share of traffic


@dataclass(frozen=True)
class DetectionConfig:
    window_days: int = 7
    baseline_days: int = 21
    min_rel_change: float = 0.20          # level shift: minimum relative deterioration
    alpha: float = 0.001                  # level shift: one-sided Mann-Whitney p (strict: ~thousands of windows tested)
    extend_rel_factor: float = 0.5        # keep extending while >= min_rel * factor worse
    extend_max_gap: int = 2               # tolerated consecutive non-qualifying days
    spike_history_days: int = 14
    spike_min_history: int = 7
    spike_z: float = 3.5                  # spend spike robust z
    spike_min_rel_spend: float = 0.60     # spend must exceed baseline median by 60%
    ratio_spikes: bool = False            # one-day ratio spikes are mostly noise; sustained shifts use detector A
    spike_z_ratio: float = 5.0            # one-day ratio-metric spike (stricter)
    spike_min_rel_ratio: float = 0.40
    mad_floor_rel: float = 0.05           # MAD floor as share of median (avoid div-by-~0)
    min_expected_conversions: float = 5.0
    min_daily_impressions: int = 2000
    min_daily_clicks: int = 100
    min_daily_conversions: float = 3.0


@dataclass
class DetectedAnomaly:
    campaign_id: str
    campaign_name: str
    metric: str                 # cpa | cvr | ... | spend | conversions
    direction: str              # up | down
    anomaly_type: str           # level_shift | spike | overpacing | zero_conversion
    window_start: date
    window_end: date
    baseline_start: date
    baseline_end: date
    baseline_value: float | None
    current_value: float | None
    change_pct: float | None
    robust_z: float | None
    p_value: float | None
    method: str
    severity: str = "low"
    est_impact: dict[str, float] = field(default_factory=dict)
    contributions: dict[str, dict[str, Any]] = field(default_factory=dict)
    incident_key: str = ""
    is_primary: bool = False

    @property
    def days(self) -> int:
        return (self.window_end - self.window_start).days + 1

    def as_dict(self) -> dict[str, Any]:
        d = asdict(self)
        for k in ("window_start", "window_end", "baseline_start", "baseline_end"):
            d[k] = d[k].isoformat()
        return d


# ------------------------------------------------------------------ helpers
def _ratio(num: float | None, den: float | None, mult: float) -> float | None:
    return safe_div(num, den, mult)


def _bad_rel(value: float | None, base: float | None, direction: str) -> float | None:
    """Relative deterioration (>0 = worse) of value vs base."""
    if value is None or base is None or base == 0:
        return None
    rel = (value - base) / abs(base)
    return rel if direction == "up" else -rel


def daily_campaign_frame(df: pd.DataFrame) -> pd.DataFrame:
    g = df.groupby(["campaign_id", "date"], sort=True)[VOLUMES].sum(min_count=1).reset_index()
    names = df.groupby("campaign_id")["campaign_name"].first()
    g["campaign_name"] = g["campaign_id"].map(names)
    return g


def _daily_metric(d: pd.DataFrame, metric: str) -> np.ndarray:
    num, den, mult, _ = RATIO_METRICS[metric]
    n = d[num].to_numpy(dtype=float)
    m = d[den].to_numpy(dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where((m > 0) & ~np.isnan(n), n / m * mult, np.nan)
    return out


def _volume_ok(d: pd.DataFrame, metric: str, cfg: DetectionConfig) -> np.ndarray:
    imp = d["impressions"].to_numpy(dtype=float)
    clk = d["clicks"].to_numpy(dtype=float)
    conv = d["conversions"].to_numpy(dtype=float)
    rev = d["revenue"].to_numpy(dtype=float)
    if metric in ("ctr", "cpm"):
        return imp >= cfg.min_daily_impressions
    if metric in ("cvr", "cpc"):
        return clk >= cfg.min_daily_clicks
    if metric == "cpa":
        return conv >= cfg.min_daily_conversions
    if metric == "roas":
        return ~np.isnan(rev) & (d["spend"].to_numpy(dtype=float) > 0)
    return np.ones(len(d), dtype=bool)


def _window_value(d: pd.DataFrame, lo: int, hi: int, metric: str) -> float | None:
    """Ratio-of-sums over positional rows [lo, hi]."""
    num, den, mult, _ = RATIO_METRICS[metric]
    sl = d.iloc[lo:hi + 1]
    return _ratio(_clean_sum(sl[num]), _clean_sum(sl[den]), mult)


def _clean_sum(s: pd.Series) -> float | None:
    v = s.sum(min_count=1)
    return None if pd.isna(v) else float(v)


# ------------------------------------------------------------------ detector A: level shift
def _detect_level_shifts(d: pd.DataFrame, metric: str, cfg: DetectionConfig) -> list[DetectedAnomaly]:
    _, _, _, direction = RATIO_METRICS[metric]
    vals = _daily_metric(d, metric)
    ok = _volume_ok(d, metric, cfg)
    vals = np.where(ok, vals, np.nan)
    n = len(d)
    W, B = cfg.window_days, cfg.baseline_days
    out: list[DetectedAnomaly] = []
    t = W + B - 1
    while t < n:
        w_lo, b_lo, b_hi = t - W + 1, t - W - B + 1, t - W
        base = _window_value(d, b_lo, b_hi, metric)
        cur = _window_value(d, w_lo, t, metric)
        rel = _bad_rel(cur, base, direction)
        if rel is None or rel < cfg.min_rel_change:
            t += 1
            continue
        wv, bv = vals[w_lo:t + 1], vals[b_lo:b_hi + 1]
        wv, bv = wv[~np.isnan(wv)], bv[~np.isnan(bv)]
        if len(wv) < 4 or len(bv) < 10:
            t += 1
            continue
        alt = "greater" if direction == "up" else "less"
        p = float(stats.mannwhitneyu(wv, bv, alternative=alt).pvalue)
        if p >= cfg.alpha:
            t += 1
            continue

        # change point: split of [w_lo, t] maximizing |mean(after) - mean(base)| * sqrt(len(after))
        bmean = float(np.mean(bv))
        best_k, best_s = w_lo, -1.0
        for k in range(w_lo, t + 1):
            seg = vals[k:t + 1]
            seg = seg[~np.isnan(seg)]
            if len(seg) == 0:
                continue
            s = (np.mean(seg) - bmean) * (1 if direction == "up" else -1) * math.sqrt(len(seg))
            if s > best_s:
                best_k, best_s = k, s
        cp = best_k
        fb_lo, fb_hi = max(0, cp - B), cp - 1
        frozen = _window_value(d, fb_lo, fb_hi, metric)

        # extend forward on a 3-day rolling metric vs the frozen baseline
        end, gap, j = t, 0, t + 1
        while j < n:
            r3 = _bad_rel(_window_value(d, max(cp, j - 2), j, metric), frozen, direction)
            if r3 is not None and r3 >= cfg.min_rel_change * cfg.extend_rel_factor:
                end, gap = j, 0
            else:
                gap += 1
                if gap > cfg.extend_max_gap:
                    break
            j += 1
        # trim trailing days that are not themselves worse than baseline
        while end > cp:
            r1 = _bad_rel(vals[end] if not np.isnan(vals[end]) else None, frozen, direction)
            if r1 is not None and r1 >= cfg.min_rel_change * cfg.extend_rel_factor:
                break
            end -= 1

        cur_v = _window_value(d, cp, end, metric)
        ep_vals = vals[cp:end + 1]
        ep_vals = ep_vals[~np.isnan(ep_vals)]
        fb_vals = vals[fb_lo:fb_hi + 1]
        fb_vals = fb_vals[~np.isnan(fb_vals)]
        p_ep = float(stats.mannwhitneyu(ep_vals, fb_vals, alternative=alt).pvalue) if len(ep_vals) and len(fb_vals) else p
        out.append(DetectedAnomaly(
            campaign_id=d["campaign_id"].iat[0], campaign_name=d["campaign_name"].iat[0],
            metric=metric, direction=direction, anomaly_type="level_shift",
            window_start=d["date"].iat[cp], window_end=d["date"].iat[end],
            baseline_start=d["date"].iat[fb_lo], baseline_end=d["date"].iat[fb_hi],
            baseline_value=frozen, current_value=cur_v,
            change_pct=None if frozen in (None, 0) or cur_v is None else (cur_v - frozen) / abs(frozen),
            robust_z=None, p_value=p_ep, method="level_shift: 7d window vs 21d baseline, one-sided Mann-Whitney U",
        ))
        t = end + W  # next window starts after this episode
    return out


# ------------------------------------------------------------------ detector B: spikes
def _robust_z(x: float, hist: np.ndarray, cfg: DetectionConfig) -> tuple[float, float]:
    med = float(np.median(hist))
    mad = float(np.median(np.abs(hist - med)))
    mad = max(mad, cfg.mad_floor_rel * abs(med), 1e-12)
    return 0.6745 * (x - med) / mad, med


def _detect_spikes(d: pd.DataFrame, metric: str, cfg: DetectionConfig) -> list[DetectedAnomaly]:
    is_spend = metric == "spend"
    if is_spend:
        vals, direction = d["spend"].to_numpy(dtype=float), "up"
        z_thr, rel_thr = cfg.spike_z, cfg.spike_min_rel_spend
    else:
        vals = np.where(_volume_ok(d, metric, cfg), _daily_metric(d, metric), np.nan)
        direction = RATIO_METRICS[metric][3]
        z_thr, rel_thr = cfg.spike_z_ratio, cfg.spike_min_rel_ratio
    flags: list[tuple[int, float, float]] = []
    H = cfg.spike_history_days
    for t in range(cfg.spike_min_history, len(d)):
        if np.isnan(vals[t]):
            continue
        hist = vals[max(0, t - H):t]
        hist = hist[~np.isnan(hist)]
        if len(hist) < cfg.spike_min_history:
            continue
        z, med = _robust_z(vals[t], hist, cfg)
        rel = _bad_rel(vals[t], med, direction)
        bad_z = z if direction == "up" else -z
        if rel is not None and rel >= rel_thr and bad_z >= z_thr:
            flags.append((t, bad_z, med))

    # merge consecutive flagged days (gap <= 1)
    out: list[DetectedAnomaly] = []
    i = 0
    while i < len(flags):
        j = i
        while j + 1 < len(flags) and flags[j + 1][0] - flags[j][0] <= 2:
            j += 1
        lo, hi = flags[i][0], flags[j][0]
        b_lo, b_hi = max(0, lo - H), lo - 1
        if is_spend:
            days = hi - lo + 1
            base_daily = float(np.median(vals[b_lo:b_hi + 1]))
            cur_daily = float(np.mean(vals[lo:hi + 1]))
            base_v, cur_v = base_daily, cur_daily
        else:
            base_v, cur_v = _window_value(d, b_lo, b_hi, metric), _window_value(d, lo, hi, metric)
        out.append(DetectedAnomaly(
            campaign_id=d["campaign_id"].iat[0], campaign_name=d["campaign_name"].iat[0],
            metric=metric, direction=direction, anomaly_type="overpacing" if is_spend else "spike",
            window_start=d["date"].iat[lo], window_end=d["date"].iat[hi],
            baseline_start=d["date"].iat[b_lo], baseline_end=d["date"].iat[b_hi],
            baseline_value=base_v, current_value=cur_v,
            change_pct=None if not base_v or cur_v is None else (cur_v - base_v) / abs(base_v),
            robust_z=float(max(f[1] for f in flags[i:j + 1])), p_value=None,
            method=("overpacing: daily spend robust z vs trailing 14d median/MAD" if is_spend
                    else "spike: one-day robust z vs trailing 14d median/MAD"),
        ))
        i = j + 1
    return out


# ------------------------------------------------------------------ detector C: zero conversions
def _detect_zero_conversions(d: pd.DataFrame, cfg: DetectionConfig) -> list[DetectedAnomaly]:
    clicks = d["clicks"].to_numpy(dtype=float)
    conv = d["conversions"].to_numpy(dtype=float)
    spend = d["spend"].to_numpy(dtype=float)
    H = cfg.spike_history_days
    flagged: list[tuple[int, float, float]] = []  # (idx, expected, baseline_cvr)
    for t in range(cfg.spike_min_history, len(d)):
        if conv[t] != 0 or spend[t] <= 0:
            continue
        lo = max(0, t - H)
        base_cvr = safe_div(conv[lo:t].sum(), clicks[lo:t].sum())
        if not base_cvr:
            continue
        lam = clicks[t] * base_cvr
        if lam >= cfg.min_expected_conversions:
            flagged.append((t, lam, base_cvr))
    out: list[DetectedAnomaly] = []
    i = 0
    while i < len(flagged):
        j = i
        while j + 1 < len(flagged) and flagged[j + 1][0] == flagged[j][0] + 1:
            j += 1
        lo, hi = flagged[i][0], flagged[j][0]
        expected = sum(f[1] for f in flagged[i:j + 1])
        b_lo = max(0, lo - H)
        out.append(DetectedAnomaly(
            campaign_id=d["campaign_id"].iat[0], campaign_name=d["campaign_name"].iat[0],
            metric="conversions", direction="down", anomaly_type="zero_conversion",
            window_start=d["date"].iat[lo], window_end=d["date"].iat[hi],
            baseline_start=d["date"].iat[b_lo], baseline_end=d["date"].iat[lo - 1],
            baseline_value=float(expected), current_value=0.0, change_pct=-1.0,
            robust_z=None, p_value=float(math.exp(-expected)),
            method="zero_conversion: 0 conversions where trailing 14d CVR implies λ ≥ 5 (Poisson P(0)=e^-λ)",
        ))
        i = j + 1
    return out


# ------------------------------------------------------------------ impact & severity
def _window_sums(d: pd.DataFrame, start: date, end: date) -> dict[str, float | None]:
    sl = d[(d["date"] >= start) & (d["date"] <= end)]
    return {c: _clean_sum(sl[c]) for c in VOLUMES}


def estimate_impact(a: DetectedAnomaly, d: pd.DataFrame) -> dict[str, float]:
    """Deterministic, conservative impact estimates (currency in dataset units)."""
    w = _window_sums(d, a.window_start, a.window_end)
    b = _window_sums(d, a.baseline_start, a.baseline_end)
    imp: dict[str, float] = {"window_spend": round(w["spend"] or 0.0, 2)}
    spend, clicks, conv, impr, rev = (w[k] or 0.0 for k in ("spend", "clicks", "conversions", "impressions", "revenue"))
    b_cpa = safe_div(b["spend"], b["conversions"])
    b_cvr = safe_div(b["conversions"], b["clicks"])
    b_cpc = safe_div(b["spend"], b["clicks"])
    b_cpm = safe_div(b["spend"], b["impressions"], 1000)
    b_roas = safe_div(b["revenue"], b["spend"])
    if a.metric in ("cpa", "cvr") and b_cpa:
        imp["excess_spend"] = max(0.0, spend - conv * b_cpa)
    if a.metric == "cvr" and b_cvr is not None:
        imp["lost_conversions"] = max(0.0, clicks * b_cvr - conv)
    if a.metric in ("ctr", "cpc") and b_cpc:
        imp["excess_spend"] = max(0.0, spend - clicks * b_cpc)
    if a.metric == "cpm" and b_cpm:
        imp["excess_spend"] = max(0.0, spend - impr / 1000 * b_cpm)
    if a.metric == "roas" and b_roas is not None and w["revenue"] is not None:
        imp["lost_revenue"] = max(0.0, spend * b_roas - rev)
    if a.metric == "spend":
        b_days = max(1, (a.baseline_end - a.baseline_start).days + 1)
        base_daily = (b["spend"] or 0.0) / b_days
        imp["excess_spend"] = max(0.0, spend - base_daily * a.days)
    if a.metric == "conversions":
        imp["lost_conversions"] = float(a.baseline_value or 0.0)
        imp["spend_without_conversions"] = spend
    return {k: round(v, 2) for k, v in imp.items()}


def assign_severity(a: DetectedAnomaly) -> str:
    mag = abs(a.change_pct or 0.0)
    share = (a.est_impact.get("excess_spend", 0.0) / a.est_impact["window_spend"]) if a.est_impact.get("window_spend") else 0.0
    if a.anomaly_type == "zero_conversion":
        return "high"
    if a.anomaly_type == "overpacing":
        return "high" if mag >= 1.0 else "medium"
    if mag >= 0.40 or share >= 0.25:
        return "high"
    if mag >= 0.25:
        return "medium"
    return "low"


# ------------------------------------------------------------------ root cause
def attribute(a: DetectedAnomaly, rows: pd.DataFrame, dims: list[str] | None = None) -> dict[str, dict[str, Any]]:
    """Which segments drive the change? Counterfactual per segment: set its rate back to
    baseline (keeping its window denominator) and measure how much of the total change disappears.
    """
    if a.metric not in RATIO_METRICS and a.metric != "conversions":
        return {}
    metric = "cvr" if a.metric == "conversions" else a.metric
    num, den, mult, _ = RATIO_METRICS[metric]
    c = rows[rows["campaign_id"] == a.campaign_id]
    win = c[(c["date"] >= a.window_start) & (c["date"] <= a.window_end)]
    base = c[(c["date"] >= a.baseline_start) & (c["date"] <= a.baseline_end)]
    total_w = _ratio(_clean_sum(win[num]), _clean_sum(win[den]), mult)
    total_b = _ratio(_clean_sum(base[num]), _clean_sum(base[den]), mult)
    if total_w is None or total_b is None or total_w == total_b:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for dim in dims or ROOT_CAUSE_DIMENSIONS:
        if dim not in c.columns or c[dim].nunique(dropna=True) < 2:
            continue
        gw = win.groupby(dim)[[num, den]].sum(min_count=1)
        gb = base.groupby(dim)[[num, den]].sum(min_count=1)
        W_num, W_den = _clean_sum(win[num]) or 0.0, _clean_sum(win[den]) or 0.0
        segs = []
        for seg, r in gw.iterrows():
            rate_w = _ratio(r[num], r[den], mult)
            rate_b = _ratio(gb.loc[seg, num], gb.loc[seg, den], mult) if seg in gb.index else None
            if rate_b is None or r[den] in (None, 0):
                continue
            cf_num = W_num - float(r[num]) + float(r[den]) * rate_b / mult
            cf_total = _ratio(cf_num, W_den, mult)
            share = (total_w - cf_total) / (total_w - total_b) if cf_total is not None else None
            segs.append({
                "segment": str(seg),
                "baseline_value": rate_b, "current_value": rate_w,
                "change_pct": None if not rate_b or rate_w is None else (rate_w - rate_b) / abs(rate_b),
                "share_of_denominator": safe_div(r[den], W_den),
                "contribution_share": share,
            })
        segs.sort(key=lambda s: -(s["contribution_share"] or -1e9))
        if segs:
            top = segs[0]
            # Concentrated = one segment explains most of the change, well beyond its traffic share.
            concentrated = bool(
                top["contribution_share"] is not None and top["share_of_denominator"] is not None
                and top["contribution_share"] >= CONCENTRATION_MIN_SHARE
                and top["contribution_share"] - top["share_of_denominator"] >= CONCENTRATION_MIN_EXCESS
            )
            out[dim] = {"top_segment": top["segment"], "concentrated": concentrated, "segments": segs}
    return out


# ------------------------------------------------------------------ orchestration
def _merge_duplicates(items: list[DetectedAnomaly]) -> list[DetectedAnomaly]:
    """Same campaign+metric with overlapping windows: keep the longer/stronger one."""
    items = sorted(items, key=lambda a: (a.campaign_id, a.metric, a.window_start))
    kept: list[DetectedAnomaly] = []
    for a in items:
        prev = kept[-1] if kept else None
        if prev and prev.campaign_id == a.campaign_id and prev.metric == a.metric and a.window_start <= prev.window_end:
            if a.days > prev.days:
                kept[-1] = a
            continue
        kept.append(a)
    return kept


def _group_incidents(items: list[DetectedAnomaly]) -> None:
    by_campaign: dict[str, list[DetectedAnomaly]] = {}
    for a in items:
        by_campaign.setdefault(a.campaign_id, []).append(a)
    sev_rank = {"high": 0, "medium": 1, "low": 2}
    for cid, lst in by_campaign.items():
        lst.sort(key=lambda a: a.window_start)
        groups: list[list[DetectedAnomaly]] = []
        for a in lst:
            for g in groups:
                if any(a.window_start <= x.window_end and x.window_start <= a.window_end for x in g):
                    g.append(a)
                    break
            else:
                groups.append([a])
        for g in groups:
            key = f"{cid}:{min(x.window_start for x in g).isoformat()}"
            def order(x: DetectedAnomaly) -> tuple:
                m = "zero_conversion" if x.anomaly_type == "zero_conversion" else x.metric
                return (sev_rank[x.severity], FUNNEL_ORDER.index(m))
            primary = min(g, key=order)
            for x in g:
                x.incident_key, x.is_primary = key, x is primary


def detect(rows: pd.DataFrame, cfg: DetectionConfig | None = None) -> list[DetectedAnomaly]:
    """rows: standardized ad records (any granularity, one dataset)."""
    cfg = cfg or DetectionConfig()
    if rows.empty:
        return []
    rows = rows.copy()
    rows["date"] = pd.to_datetime(rows["date"]).dt.date
    daily = daily_campaign_frame(rows)
    found: list[DetectedAnomaly] = []
    for _, d in daily.groupby("campaign_id", sort=True):
        d = d.sort_values("date").reset_index(drop=True)
        for metric in RATIO_METRICS:
            if metric == "roas" and d["revenue"].isna().all():
                continue
            found += _detect_level_shifts(d, metric, cfg)
            if cfg.ratio_spikes:
                found += _detect_spikes(d, metric, cfg)
        found += _detect_spikes(d, "spend", cfg)
        found += _detect_zero_conversions(d, cfg)
    found = _merge_duplicates(found)
    daily_by_c = {cid: g.sort_values("date") for cid, g in daily.groupby("campaign_id")}
    for a in found:
        a.est_impact = estimate_impact(a, daily_by_c[a.campaign_id])
        a.severity = assign_severity(a)
        a.contributions = attribute(a, rows)
    _group_incidents(found)
    sev_rank = {"high": 0, "medium": 1, "low": 2}
    found.sort(key=lambda a: (sev_rank[a.severity], -(a.est_impact.get("excess_spend") or 0), a.campaign_id))
    return found


def metric_label(metric: str) -> str:
    return METRICS[metric].label if metric in METRICS else metric
