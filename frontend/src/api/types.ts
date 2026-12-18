export type MetricKey =
  | "spend" | "impressions" | "clicks" | "conversions" | "revenue"
  | "ctr" | "cpc" | "cpm" | "cvr" | "cpa" | "roas";

export type MetricValues = Record<MetricKey, number | null>;

export interface Issue { code: string; message: string; count: number; sample_rows: number[] }

export interface QualityReport {
  rows_total: number;
  rows_loaded: number;
  rows_dropped: number;
  errors: Issue[];
  warnings: Issue[];
  has_revenue: boolean;
  date_min: string;
  date_max: string;
  campaign_count: number;
  dimensions: string[];
  disclaimer?: string;
}

export interface Dataset {
  id: number;
  name: string;
  source_type: "synthetic" | "upload";
  is_synthetic: boolean;
  file_name: string | null;
  row_count: number;
  date_min: string;
  date_max: string;
  column_mapping: Record<string, string | null> | null;
  quality_report: QualityReport | null;
  created_at: string;
}

export interface PeriodRange { start: string; end: string }

export interface OverviewMetric { value: number | null; previous: number | null; change_pct: number | null }

export interface Overview {
  period: PeriodRange;
  compare_period: PeriodRange | null;
  compare_fully_covered: boolean;
  metrics: Record<MetricKey, OverviewMetric>;
}

export type TimeseriesPoint = { date: string } & MetricValues;
export interface Timeseries { period: PeriodRange; granularity: "day" | "week"; points: TimeseriesPoint[] }

export type BreakdownRow = { key: string; label: string; spend_share: number | null; change_pct: MetricValues } & MetricValues;
export interface Breakdown { period: PeriodRange; compare_period: PeriodRange | null; by: string; rows: BreakdownRow[] }

export interface Filters {
  date_min: string;
  date_max: string;
  campaign_id: string[];
  ad_group: string[];
  channel: string[];
  objective: string[];
  region: string[];
  device: string[];
  campaigns: { id: string; name: string }[];
}

export interface MetricDefinition {
  key: MetricKey; label: string; unit: "currency" | "count" | "ratio";
  higher_is_better: boolean; formula: string; description: string;
}

export interface Preview {
  columns: string[];
  row_count: number;
  suggested_mapping: Record<string, string | null>;
  missing_required: string[];
  sample: Record<string, string>[];
}

export type Dimension = "campaign_id" | "ad_group" | "channel" | "objective" | "region" | "device";

export interface Scope {
  dataset_id: number;
  start: string;
  end: string;
  compare?: "previous" | "none";
  campaign_id?: string[];
  channel?: string[];
  region?: string[];
  device?: string[];
  objective?: string[];
  ad_group?: string[];
}

export type Severity = "high" | "medium" | "low";

export interface SegmentContribution {
  segment: string;
  baseline_value: number | null;
  current_value: number | null;
  change_pct: number | null;
  share_of_denominator: number | null;
  contribution_share: number | null;
}

export interface DimensionAttribution { top_segment: string; concentrated: boolean; segments: SegmentContribution[] }

export interface Anomaly {
  id: number;
  dataset_id: number;
  fact_id: string | null;
  campaign_id: string;
  campaign_name: string;
  metric: MetricKey | "conversions" | "spend";
  metric_label: string;
  direction: "up" | "down";
  anomaly_type: "level_shift" | "spike" | "overpacing" | "zero_conversion";
  severity: Severity;
  window_start: string;
  window_end: string;
  baseline_start: string;
  baseline_end: string;
  days: number;
  baseline_value: number | null;
  current_value: number | null;
  change_pct: number | null;
  robust_z: number | null;
  p_value: number | null;
  est_impact: Record<string, number>;
  method: string;
  incident_key: string;
  is_primary: boolean;
  related_ids: number[];
  contributions: Record<string, DimensionAttribution>;
}

export interface DetectionRun {
  run_id: string; created_at: string; anomaly_count: number; incident_count: number;
  duration_ms: number | null; config: Record<string, unknown> | null;
}

export interface AnomalyList { run: DetectionRun | null; anomalies: Anomaly[] }

export type KBDocType = "metric_definition" | "strategy" | "case_study" | "custom";

export interface KBDoc {
  id: number; title: string; doc_type: KBDocType; source: "builtin" | "upload"; is_fictional: boolean;
  file_name: string | null; tags: string[] | null; chunk_count: number; created_at: string;
}
export interface KBDocDetail extends KBDoc { content: string | null }
export interface KBHit {
  chunk_id: string; document_id: number; title: string; doc_type: KBDocType; section: string | null;
  is_fictional: boolean; text: string; score: number;
}
export interface KBSearchResult { query: string; latency_ms: number; embedding_model: string; hits: KBHit[] }
export interface KBStatus {
  embedding_provider: string; embedding_model: string | null; documents: number; chunks: number;
  indexed_chunks: number; available: boolean; error: string | null;
}

export type ItemStatus = "draft" | "in_review" | "approved" | "rejected" | "superseded";

export interface FactOut {
  id: string; key: string; label: string; value: number | null; unit: string; group: string; display: string;
}
export interface KbSource {
  id: string; chunk_id: string; document_id: number; title: string; doc_type: KBDocType; section: string | null;
  is_fictional: boolean; text: string; score: number;
}
export interface ItemValidation {
  passed: boolean;
  schema_ok?: boolean;
  numeric_violations?: { where: string; number: string; context: string }[];
  contradictions?: string[];
  unknown_references?: string[];
  uncited_items?: string[];
  issues?: ({ where: string; number: string; context: string } | string)[];
  checked?: string;
}
export interface AIItemOut {
  id: number; item_type: "insight" | "recommendation"; status: ItemStatus; text: string; original_text: string;
  edited: boolean; evidence: string[]; validation: ItemValidation | null; priority_score: number | null;
  impact: number | null; confidence: number | null; effort: number | null; category: string | null;
  created_at: string; updated_at: string;
}
export interface InsightAttempt { llm_call_id: number | null; ok: boolean; error: string | null; latency_ms: number }
export interface InsightBundle {
  anomaly_id: number;
  insight: AIItemOut & { output: unknown };
  recommendations: AIItemOut[];
  facts: FactOut[];
  kb_sources: KbSource[];
  meta: { provider: string; model: string; served_by: string | null; is_mock: boolean; prompt: string;
          attempts: InsightAttempt[]; latency_ms: number; kb_query: string; kb_error: string | null };
  impact: { value: number; basis: string; formula: string } | null;
}
export interface ReviewEvent {
  id: number; action: string; reviewer: string; comment: string | null; before_text: string | null;
  after_text: string | null; created_at: string;
}
export type InsightStatusMap = Record<string, { has_insight: boolean; total: number; approved: number; rejected: number; failed_validation: number }>;

export interface ReportSection {
  key: string; title: string; kind: "ai" | "data"; item?: AIItemOut | null; markdown?: string;
}
export interface ReportReadiness { approved: number; total: number; ready: boolean; blocked_by_validation: number }
export interface ReportBundle {
  id: number; title: string; client_name: string; dataset_id: number; campaign_ids: string[];
  period: PeriodRange; compare_period: PeriodRange | null; tone: "executive" | "detailed";
  status: "draft" | "final"; version: number; created_at: string; finalized_at: string | null; is_synthetic: boolean;
  meta: { provider: string; model: string; is_mock: boolean; prompt: string; attempts: { ok: boolean }[] } | null;
  readiness: ReportReadiness; sections: ReportSection[]; facts: FactOut[];
  anomaly_count: number; approved_recommendation_count: number;
}
export interface ReportListItem {
  id: number; title: string; client_name: string; status: "draft" | "final"; version: number;
  period_start: string; period_end: string; tone: string; created_at: string; readiness: ReportReadiness;
}

export type SuiteSummary = Record<string, unknown> & { seconds?: number; skipped?: string; error?: string; note?: string };
export interface EvalRunOut {
  id: number; name: string; provider: string; model: string; status: "running" | "done" | "failed";
  config: { insight?: string; report?: string; embedding?: string; dataset_id?: number; suites?: string[] } | null;
  started_at: string; finished_at: string | null;
  summary: { is_mock?: boolean; caveat?: string | null; dataset?: { id: number; name: string; is_synthetic: boolean } | null;
             suites?: Record<string, SuiteSummary>; seconds?: number; error?: string } | null;
}
export interface EvalResultOut { id: number; metric: string; score: number | null; passed: boolean | null; details: Record<string, unknown>; latency_ms: number | null }
export interface EvalRunDetail extends EvalRunOut { results: EvalResultOut[] }
