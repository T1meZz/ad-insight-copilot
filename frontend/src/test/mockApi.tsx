import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import App from "../App";
import type { Anomaly, Dataset, MetricKey, Overview } from "../api/types";

export type Handler = (url: URL, init?: RequestInit) => unknown | Response;
export interface Call { method: string; path: string; url: URL; body?: BodyInit | null }

/** Routes fetch by "METHOD /path" (path without /api prefix). Unmatched -> 404. */
export function mockApi(routes: Record<string, Handler>) {
  const calls: Call[] = [];
  const fn = vi.fn(async (input: string, init?: RequestInit) => {
    const url = new URL(input, "http://localhost");
    const method = (init?.method ?? "GET").toUpperCase();
    const path = url.pathname.replace(/^\/api/, "");
    calls.push({ method, path, url, body: init?.body });
    const handler = routes[`${method} ${path}`];
    if (!handler) return new Response(JSON.stringify({ detail: `no mock for ${method} ${path}` }), { status: 404 });
    const out = handler(url, init);
    return out instanceof Response ? out : new Response(JSON.stringify(out), { status: 200 });
  });
  vi.stubGlobal("fetch", fn);
  return { calls };
}

export function renderApp(path = "/") {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

export const SYSTEM_ROUTES: Record<string, Handler> = {
  "GET /health": () => ({ status: "ok", app: "AdInsight Copilot", version: "0.1.0", database: "ok" }),
  "GET /settings/llm": () => ({ provider: "mock", model: "mock-template-v1", base_url: null, is_mock: true, configured: true, api_key_set: false }),
};

export const DEMO: Dataset = {
  id: 1, name: "Synthetic Demo Dataset (fictional brands)", source_type: "synthetic", is_synthetic: true,
  file_name: "synthetic_demo_campaigns.csv", row_count: 9720, date_min: "2026-01-01", date_max: "2026-03-31",
  column_mapping: null, created_at: "2026-12-18T00:00:00Z",
  quality_report: { rows_total: 9720, rows_loaded: 9720, rows_dropped: 0, errors: [], warnings: [], has_revenue: true,
    date_min: "2026-01-01", date_max: "2026-03-31", campaign_count: 12, dimensions: ["ad_group"] },
};

const KEYS: MetricKey[] = ["spend", "impressions", "clicks", "conversions", "revenue", "ctr", "cpc", "cpm", "cvr", "cpa", "roas"];
export function metricValues(over: Partial<Record<MetricKey, number | null>> = {}) {
  const base: Record<MetricKey, number | null> = { spend: 1000, impressions: 100000, clicks: 1000, conversions: 50, revenue: 3000,
    ctr: 0.01, cpc: 1, cpm: 10, cvr: 0.05, cpa: 20, roas: 3 };
  return { ...base, ...over };
}

export function overview(values = metricValues(), previous: Partial<Record<MetricKey, number | null>> | null = metricValues(),
  change: Partial<Record<MetricKey, number | null>> = {}): Overview {
  return {
    period: { start: "2026-03-04", end: "2026-03-31" },
    compare_period: previous ? { start: "2026-02-04", end: "2026-03-03" } : null,
    compare_fully_covered: previous != null,
    metrics: Object.fromEntries(KEYS.map((k) => [k, { value: values[k], previous: previous ? previous[k] ?? null : null, change_pct: change[k] ?? (previous ? 0 : null) }])) as Overview["metrics"],
  };
}

export function breakdownRow(key: string, label: string, over: Partial<Record<MetricKey, number | null>> = {}, change: Partial<Record<MetricKey, number | null>> = {}) {
  return { key, label, spend_share: 0.5, ...metricValues(over),
    change_pct: Object.fromEntries(KEYS.map((k) => [k, change[k] ?? 0])) };
}

export function anomaly(over: Partial<Anomaly> = {}): Anomaly {
  return {
    id: 1, dataset_id: 1, fact_id: "F-A-0001", campaign_id: "C03", campaign_name: "Beta Feed", metric: "cvr", metric_label: "CVR",
    direction: "down", anomaly_type: "level_shift", severity: "high", window_start: "2026-03-14", window_end: "2026-03-31",
    baseline_start: "2026-02-21", baseline_end: "2026-03-13", days: 18, baseline_value: 0.0322, current_value: 0.021,
    change_pct: -0.347, robust_z: null, p_value: 7.4e-8, est_impact: { window_spend: 30384.88, excess_spend: 10397.48, lost_conversions: 398.81 },
    method: "level_shift: 7d window vs 21d baseline, one-sided Mann-Whitney U", incident_key: "C03:2026-03-14", is_primary: true,
    related_ids: [], contributions: {
      device: { top_segment: "mobile", concentrated: true, segments: [
        { segment: "mobile", baseline_value: 0.0261, current_value: 0.0112, change_pct: -0.571, share_of_denominator: 0.63, contribution_share: 0.84 },
        { segment: "desktop", baseline_value: 0.0454, current_value: 0.0393, change_pct: -0.134, share_of_denominator: 0.27, contribution_share: 0.15 },
      ] },
      ad_group: { top_segment: "Retargeting", concentrated: false, segments: [
        { segment: "Retargeting", baseline_value: 0.0556, current_value: 0.032, change_pct: -0.425, share_of_denominator: 0.27, contribution_share: 0.57 },
      ] },
    },
    ...over,
  };
}
