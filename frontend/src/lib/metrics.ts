import type { MetricKey } from "../api/types";

export interface MetricMeta {
  key: MetricKey;
  label: string;
  unit: "currency" | "count" | "ratio" | "multiple";
  /** null = no inherent good/bad direction (shown neutral) */
  higherIsBetter: boolean | null;
  /** decimals for currency values shown in full */
  decimals?: number;
  formula: string;
}

/** Display metadata. Values themselves always come from the backend metrics engine. */
export const METRIC_META: Record<MetricKey, MetricMeta> = {
  spend: { key: "spend", label: "Spend", unit: "currency", higherIsBetter: null, formula: "Σ spend" },
  impressions: { key: "impressions", label: "Impressions", unit: "count", higherIsBetter: true, formula: "Σ impressions" },
  clicks: { key: "clicks", label: "Clicks", unit: "count", higherIsBetter: true, formula: "Σ clicks" },
  conversions: { key: "conversions", label: "Conversions", unit: "count", higherIsBetter: true, formula: "Σ conversions" },
  revenue: { key: "revenue", label: "Revenue", unit: "currency", higherIsBetter: true, formula: "Σ revenue" },
  ctr: { key: "ctr", label: "CTR", unit: "ratio", higherIsBetter: true, formula: "Σ clicks ÷ Σ impressions" },
  cpc: { key: "cpc", label: "CPC", unit: "currency", higherIsBetter: false, decimals: 2, formula: "Σ spend ÷ Σ clicks" },
  cpm: { key: "cpm", label: "CPM", unit: "currency", higherIsBetter: false, decimals: 2, formula: "Σ spend ÷ Σ impressions × 1000" },
  cvr: { key: "cvr", label: "CVR", unit: "ratio", higherIsBetter: true, formula: "Σ conversions ÷ Σ clicks" },
  cpa: { key: "cpa", label: "CPA", unit: "currency", higherIsBetter: false, decimals: 2, formula: "Σ spend ÷ Σ conversions" },
  roas: { key: "roas", label: "ROAS", unit: "multiple", higherIsBetter: true, formula: "Σ revenue ÷ Σ spend" },
};

export const HEADLINE_METRICS: MetricKey[] = ["spend", "revenue", "roas", "cpa", "conversions"];
export const SECONDARY_METRICS: MetricKey[] = ["impressions", "clicks", "ctr", "cpc", "cpm", "cvr"];
export const TREND_METRICS: MetricKey[] = ["spend", "revenue", "roas", "cpa", "conversions", "ctr", "cvr", "cpc", "cpm"];
