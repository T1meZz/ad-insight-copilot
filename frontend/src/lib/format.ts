import { locale } from "../i18n/core";
import type { MetricKey } from "../api/types";
import { METRIC_META } from "./metrics";

export const DASH = "—";

const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });
const int = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 });

export function formatMetric(key: MetricKey, v: number | null | undefined, opts: { compact?: boolean } = {}): string {
  if (v === null || v === undefined || Number.isNaN(v)) return DASH;
  const m = METRIC_META[key];
  switch (m.unit) {
    case "currency":
      if (m.decimals) return `$${v.toLocaleString("en-US", { minimumFractionDigits: m.decimals, maximumFractionDigits: m.decimals })}`;
      return opts.compact && Math.abs(v) >= 1_000 ? `$${compact.format(v)}` : `$${int.format(v)}`;
    case "count":
      return opts.compact && Math.abs(v) >= 10_000 ? compact.format(v) : int.format(v);
    case "ratio":
      return `${(v * 100).toFixed(2)}%`;
    case "multiple":
      return `${v.toFixed(2)}x`;
  }
}

export function formatChange(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return DASH;
  const pct = v * 100;
  if (Math.abs(pct) < 0.05) return "0.0%";
  const s = Math.abs(pct) >= 100 ? pct.toFixed(0) : pct.toFixed(1);
  return `${pct > 0 ? "+" : pct < 0 ? "" : "±"}${s}%`;
}

/** good | bad | neutral given metric polarity. Small moves (<1%) are neutral. */
export function changeTone(key: MetricKey, v: number | null | undefined): "good" | "bad" | "neutral" {
  const better = METRIC_META[key].higherIsBetter;
  if (v === null || v === undefined || Math.abs(v) < 0.01 || better === null) return "neutral";
  const up = v > 0;
  return up === better ? "good" : "bad";
}

const formats = (l: string) => [new Intl.DateTimeFormat(l, { month: "short", day: "numeric", timeZone: "UTC" }), new Intl.DateTimeFormat(l, { month: "short", day: "numeric", year: "numeric", timeZone: "UTC" })];
const DATES: Record<string, Intl.DateTimeFormat[]> = { "en-US": formats("en-US"), "zh-CN": formats("zh-CN") };

export const fmtDate = (iso: string, withYear = false) => DATES[locale()][withYear ? 1 : 0].format(new Date(`${iso}T00:00:00Z`));
export const fmtRange = (r: { start: string; end: string }) => `${fmtDate(r.start)} – ${fmtDate(r.end, true)}`;

export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}
