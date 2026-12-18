import type { Anomaly, MetricKey, Severity } from "../api/types";
import { formatChange, formatMetric } from "./format";

export const TYPE_LABEL: Record<Anomaly["anomaly_type"], string> = {
  level_shift: "Sustained shift",
  spike: "One-day spike",
  overpacing: "Overpacing",
  zero_conversion: "Zero conversions",
};

export const SEVERITY_ORDER: Record<Severity, number> = { high: 0, medium: 1, low: 2 };

export function isMetricKey(m: string): m is MetricKey {
  return ["spend", "impressions", "clicks", "conversions", "revenue", "ctr", "cpc", "cpm", "cvr", "cpa", "roas"].includes(m);
}

/** Value formatting for an anomaly's baseline/current values. Spend overpacing is per-day. */
export function fmtAnomalyValue(a: Anomaly, v: number | null): string {
  if (a.anomaly_type === "zero_conversion") return v == null ? "—" : `${Math.round(v).toLocaleString()} conv.`;
  if (a.metric === "spend") return v == null ? "—" : `${formatMetric("spend", v)}/day`;
  return isMetricKey(a.metric) ? formatMetric(a.metric, v) : String(v ?? "—");
}

/** One-line deterministic headline built only from computed fields. */
export function headline(a: Anomaly): string {
  switch (a.anomaly_type) {
    case "zero_conversion":
      return `No conversions recorded for ${a.days} day${a.days > 1 ? "s" : ""} (≈${Math.round(a.baseline_value ?? 0)} expected)`;
    case "overpacing":
      return `Daily spend ${formatChange(a.change_pct)} above its 14-day median`;
    default:
      return `${a.metric_label} ${a.direction === "up" ? "rose" : "fell"} ${formatChange(Math.abs(a.change_pct ?? 0)).replace("+", "")} vs baseline`;
  }
}

export function primaryImpact(a: Anomaly): { label: string; value: string } | null {
  const i = a.est_impact;
  if (i.excess_spend) return { label: "Est. excess spend", value: formatMetric("spend", i.excess_spend, { compact: true }) };
  if (i.lost_conversions) return { label: "Est. lost conversions", value: Math.round(i.lost_conversions).toLocaleString() };
  if (i.lost_revenue) return { label: "Est. lost revenue", value: formatMetric("revenue", i.lost_revenue, { compact: true }) };
  return null;
}

export const IMPACT_LABEL: Record<string, string> = {
  window_spend: "Spend in window",
  excess_spend: "Est. excess spend",
  lost_conversions: "Est. lost conversions",
  lost_revenue: "Est. lost revenue",
  spend_without_conversions: "Spend with zero conversions",
};

export const IMPACT_EXPLAIN: Record<string, string> = {
  excess_spend: "Window spend minus what the same output would have cost at the baseline rate.",
  lost_conversions: "Conversions expected at the baseline rate minus conversions recorded.",
  lost_revenue: "Revenue expected at baseline ROAS minus revenue recorded.",
  spend_without_conversions: "Spend on days where no conversions were recorded.",
  window_spend: "Total spend during the anomaly window.",
};

export function fmtImpact(key: string, v: number): string {
  return key === "lost_conversions" ? Math.round(v).toLocaleString() : formatMetric("spend", v);
}

export const overlaps = (a: { window_start: string; window_end: string }, r: { start: string; end: string }) =>
  a.window_start <= r.end && a.window_end >= r.start;
