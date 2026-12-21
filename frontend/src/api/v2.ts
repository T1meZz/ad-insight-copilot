import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";

export type Unit = "currency" | "ratio" | "multiple" | "count" | "number" | "pct_change" | "share" | "days";
export type Outcome = "VALIDATED_POSITIVE" | "VALIDATED_NEGATIVE" | "INCONCLUSIVE" | "GUARDRAIL_VIOLATION" | "OBSERVATIONAL_ONLY";
export type RoundState = "CREATED" | "DATA_READY" | "ANALYZING" | "DIAGNOSED" | "STRATEGY_PROPOSED" | "PENDING_APPROVAL" | "APPROVED" | "EXECUTING" | "OBSERVING" | "EVALUATING" | "COMPLETED" | "REJECTED" | "FAILED" | "CANCELLED" | "INCONCLUSIVE" | "ROLLED_BACK";
type N = number | null;

export interface Segment { dimension: string; value: string }
export interface KpiPoint { metric_id: string; name: string; unit: Unit; value: N; reference: N; vs_reference: N; vs_previous: N }
export interface Effect { lift: N; ci_low: N; ci_high: N; method: string; is_final: boolean; evidence_quality: string }
export interface TimelineRound {
  id: number; round_number: number; kind: "baseline" | "optimization"; state: RoundState; observation: [string, string]; kpi: KpiPoint | null;
  incidents: { key: string; root_metric: string; root_name: string; change: number; severity: string; segment: Segment | null; kpi_share: N }[];
  strategy: { id: number; action_type: string; label: string; target: string; params: Params; origin: string } | null;
  outcome: Outcome | null; decision: "rollout" | "rollback" | "none" | null; note: string | null; error: string | null; effect: Effect | null;
}
export interface Params { pct?: number; from?: string; to?: string }
export interface Connection {
  id: number; campaign_id: number; platform: string; environment: string; status: string; last_sync_at: string | null; next_sync_at: string | null;
  sync_interval_minutes: number | null; consecutive_failures: number;
}
export interface CampaignSummary {
  id: number; name: string; source: "simulation" | "upload"; is_demo: boolean; autonomy: string; business_type: string; profile_key: string; profile_name: string; profile_version: number;
  primary_kpi: string; kpi: KpiPoint | null; rounds: number; current_round: TimelineRound | null; last_outcome: Outcome | null; data_through: string | null; connection: Connection; reference_start: string | null; reference_end: string | null;
}
export interface Tested { round_number: number; action_type: string; label: string; target: string; params: Params; lift: N; ci_low: N; ci_high: N; outcome: Outcome; decision: string }
export interface AdGroup { name: string; device: string; audience: string; daily_budget: number; bid: number; status: string; creative_age_days: number }
export interface Capability {
  available_fields: string[]; missing_fields: string[]; available_metrics: string[]; unavailable_metrics: Record<string, string[]>; days: number; scope: string;
  capabilities: { key: string; name: string; supported: boolean; reason: string }[]; suggestions: string[];
}
export interface CampaignDetail extends CampaignSummary {
  timeline: TimelineRound[]; settings: AdGroup[]; capability: Capability | null;
  conclusions: { worked: Tested[]; failed: Tested[]; unverified: Tested[]; repeated_failures: string[]; conflicts: string[]; next_step: string; note: string };
}
export interface MetricRow { metric_id: string; metric_name: string; unit: Unit; baseline: N; current: N; change: N; p_value: N; worse: boolean; anomalous: boolean; direction_of_improvement: "higher" | "lower" | "neutral" }
export interface GraphNode extends Omit<MetricRow, "p_value" | "worse"> { formula: string; decomposition: string | null; dependencies: string[]; required_fields: string[]; aggregation_method: string; metric_definition_version: number; note: string | null; is_primary_kpi: boolean }
export interface Graph { nodes: GraphNode[]; edges: { from: string; to: string }[]; unavailable: { metric_id: string; metric_name: string; missing_fields: string[] }[] }
export interface Drill {
  dimension: string; total_change: number; rate_effect: number; mix_effect: number; concentrated: boolean; mostly_mix: boolean; top_segment: string;
  segments: { segment: string; baseline_rate: N; current_rate: N; baseline_share: number; current_share: number; rate_effect: number; mix_effect: number; share_of_change: N }[];
}
export interface Incident {
  key: string; root_metric: string; root_name: string; metrics: string[]; path: string[]; baseline: N; current: N; change: number; p_value: N; unit: Unit; kpi_share: N; onset: string | null;
  segment: Segment | null; mostly_mix: boolean; severity: "high" | "medium" | "low"; drilldown: Record<string, Drill>;
}
export interface Analysis {
  reference_window: [string, string]; observation_window: [string, string]; metrics: MetricRow[]; graph: Graph; incidents: Incident[]; capability: Capability; identity_problems: string[]; primary_kpi: string;
  attribution: { target: string; baseline: number; current: number; total_change: number; method: string; drivers: { metric_id: string; metric_name: string; contribution: number; share: N; min_marginal: number; max_marginal: number; change: N }[] } | null;
  funnel: { field: string; label: string; baseline: number; current: number }[]; daily: { date: string; value: N }[]; snapshot?: { version: number; sha256: string; rows: number };
}
export interface Fact { id: string; label: string; display: string; evidence_type: string; calculation_method: string; observation_window: string; source_data: string; origin_round: number | null }
export interface Hypothesis { incident: string; title: string; explanation: string; evidence: string[]; alternative_explanations: string[]; missing_evidence: string[]; confidence: string }
export interface Proposal {
  ok: boolean; summary: string | null; hypotheses: Hypothesis[]; facts: Fact[]; kb_sources: { id: string; title: string; section: string | null }[];
  validation: { passed: boolean; checks: Record<string, string[]> }; meta: { provider: string; model: string; is_mock: boolean; prompt: string; attempts: { ok: boolean; issues?: string[]; error?: string }[] };
}
export interface PolicyResult { passed: boolean; failed: string[]; risk_level: string; policy_label: string; rules: { rule: string; passed: boolean; detail: string }[] }
export interface Plan { design: "ab" | "geo" | "observational"; why: string; method: string; primary_metric: string; randomization_unit: string; learning_days: number; analysis_days: number; total_days: number; mde: N; mde_basis: string; min_business_lift: number; guardrails: { metric_id: string; max_relative_harm: number }[] }
export interface Strategy {
  id: number; origin: "agent" | "human"; action_type: string; label: string; target_entity: string; params: Params; trigger_metric: string | null; current_value: string; proposed_value: string; rationale: string; expected_effect: string;
  evidence_ids: string[]; risk_level: string; approval_status: string; evaluation_plan: Plan; rollback_plan: string; policy_result: PolicyResult | null;
  ranking: { score: number; success_belief: number; belief_ci: [number, number]; validated_results: number; unproven_tests_here: number; formula: string } | null;
  approvals: { id: number; decision: string; reviewer: string; comment: string | null; created_at: string }[];
}
export interface ArmResult { metric_id: string; metric_name: string; unit: Unit; control: N; treatment: N; lift: N; ci_low: N; ci_high: N; p_value: N; mde?: N; p_permutation?: N; margin?: number; status?: string; event_study?: { day: number; effect: number; ci_low: number; ci_high: number; period: "pre" | "post" }[] }
export interface Evaluation {
  id: number; is_final: boolean; outcome: Outcome; created_at: string;
  result: { reasons: string[]; evidence_quality: string; business_significant: boolean; statistically_significant: boolean; method: string; design: string; primary: ArmResult; guardrails: ArmResult[]; maturity: number; observed_days: number; planned_days: number; interim: boolean;
    alpha_at_this_look: number; window: [string, string]; learning_days_excluded: number; daily: { date: string; arm: "control" | "treatment"; value: N }[]; srm: { p_value: N; mismatch: boolean; treatment_share: N } | null;
    pretrend: { testable: boolean; passed: boolean; p_value: N; note: string } | null; direction: "higher" | "lower" };
}
export interface AuditEntry { id: number; created_at: string; actor: string; event: string; detail: Record<string, unknown>; round_id: number | null }
export interface RoundDetail {
  id: number; campaign_id: number; campaign_name: string; round_number: number; kind: string; state: RoundState; observation_start: string; observation_end: string; analysis: Analysis | null; proposal: Proposal | null;
  outcome: Outcome | null; decision: string | null; note: string | null; error: string | null; strategies: Strategy[]; execution: { status: string; environment: string; start_date: string | null; attempts: number; error: string | null; result: { treated_geos?: string[]; ended_on?: string } | null } | null;
  experiment: { design: string; plan: Plan; status: string } | null; evaluations: Evaluation[]; audit: AuditEntry[];
}
export interface Comparison { a: number; b: number; metrics: { metric_id: string; metric_name: string; unit: Unit; direction_of_improvement: string; a: N; b: N; change: N }[]; resolved: string[]; new: string[]; persisting: string[]; note: string; same_profile_version: boolean }
export interface MetricDef { metric_id: string; metric_name: string; formula: string; decomposition: string | null; unit: Unit; direction_of_improvement: string; aggregation_method: string; anomaly_min_change: number; metric_definition_version: number; note: string | null }
export interface ProfileDef {
  profile_key: string; name: string; business_type: string; objective: string; funnel: { field: string; label: string }[]; metrics: MetricDef[]; primary_kpi: string; guardrails: { metric_id: string; max_relative_harm: number }[]; extra_fields: string[]; dimensions: string[];
  windows: { baseline_days: number; observation_days: number; learning_days: number; conversion_lag_days: number }; anomaly_alpha: number; min_business_lift: number; currency: string; timezone: string; attribution_window: string;
}
export interface ProfileRow { id: number; profile_key: string; version: number; is_preset: boolean; definition: ProfileDef }
export interface MappingPreview { columns: string[]; rows: number; sample: Record<string, string | null>[]; suggested: Record<string, string | null>; targets: string[]; problems: { field: string; message: string }[] }
export interface ImportReport { rows_total: number; rows_loaded: number; issues: { code: string; count: number; message: string; dropped: boolean }[]; date_min: string; date_max: string }
export interface SyncJob { id: number; created_at: string; mode: string; trigger: string; status: string; since: string | null; until: string | null; attempts: number; result: Record<string, unknown> | null; error: string | null }
export interface ConnectionRow extends Connection { campaign_name: string; data_through: string | null; rows: number; jobs: SyncJob[] }
export interface Platform { platform: string; name: string; environment: string; status: string; read: boolean; write: boolean }
export interface Belief { business_type: string; action_type: string; trigger_metric: string; param_bucket: string; successes: number; failures: number; not_counted: number; mean: number; ci_low: number; ci_high: number }
export interface MemoryRow extends Omit<Tested, "label" | "target"> { id: number; campaign_name: string; business_type: string; trigger_metric: string; target_entity: string; counted: boolean; method: string; evidence_quality: string; environment: string }
export interface Learning { beliefs: Belief[]; memory: MemoryRow[]; versions: { version: number; created_at: string }[]; labels: Record<string, string> }
export interface BanditResult { policies: { policy: string; final_regret: number; ci_low: number; ci_high: number; curve: { round: number; regret: number }[] }[]; note: string; config: Record<string, unknown>; offline: { logged_decisions: number; true_value: number; estimates: { estimator: string; value: number; standard_error: N; error: number }[] } }
export interface Rate { value: number; correct: number; n: number; ci_low: number; ci_high: number }
export interface DiagSummary { cases: number; answered: number; metrics: Record<string, Rate>; by_kind: Record<string, { correct: number; n: number }> }
export interface MultiPolicy { label: string; runs: number; kpi_gain: number; ci_low: number; ci_high: number; tests: number; validated: number; harmful_tests: number; repeated_failures: number; unproductive_repeats: number }
interface EngineSide { ci_coverage: Rate; false_positive_rate: Rate | null; conclusive_rate: Rate | null; wrong_direction_rate: Rate | null; mean_abs_error: number }
export interface Benchmark {
  systems: { key: string; name: string; status: "evaluated" | "not_evaluated"; run: { source: string; config: Record<string, unknown>; summary: DiagSummary; created_at: string } | null }[]; suite: { version: string; per_kind: number; seed: number };
  rubric: { item: string; scale: string; guide: string }[];
  full_run: { generated_at: string; llm: string; diagnosis: { C: DiagSummary; naive_rule_reference: DiagSummary; config: { per_kind: number; seed: number } }; evaluation_engine: { experiments: number; ab: EngineSide; geo: EngineSide };
    multi_round: { config: { rounds: number; seeds: number }; scenarios: Record<string, { label: string; policies: Record<string, MultiPolicy>; memory_vs_no_memory: { kpi_difference: number; ci_low: number; ci_high: number; pairs: number } | null; note: string }> } } | null;
}
export interface Governance { version: number; config: Record<string, number | boolean | string>; autonomy_levels: Record<string, string> }
export interface Truth { label: string; note: string; effects: { round_number: number; true_lift: N; estimate: N; ci_low: N; ci_high: N; covered: boolean | null }[] }

/** GET under /v2. Everything shares one key prefix, so any change refreshes what is on screen. */
export const useV2 = <T,>(path: string | null) => useQuery({ queryKey: ["v2", path], queryFn: () => api<T>(`/v2${path}`), enabled: path != null, placeholderData: (p) => p });

export function useV2Action<T = unknown>() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ path, body, method = "POST" }: { path: string; body?: unknown; method?: "POST" | "PUT" }) =>
      api<T>(`/v2${path}`, { method, body: body instanceof FormData ? body : JSON.stringify(body ?? {}) }),
    onSettled: () => qc.invalidateQueries({ queryKey: ["v2"] }),
  });
}
