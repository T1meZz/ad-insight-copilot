import type { BadgeTone } from "../components/ui/Badge";
import type { Outcome, Params, RoundState, Unit } from "../api/v2";
import { locale } from "../i18n/core";
import { DASH, formatChange } from "./format";

export function fmtUnit(v: number | null | undefined, unit: Unit): string {
  if (v === null || v === undefined || Number.isNaN(v)) return DASH;
  switch (unit) {
    case "currency": return Math.abs(v) < 100 ? `$${v.toFixed(2)}` : `$${Math.round(v).toLocaleString("en-US")}`;
    case "ratio": return `${(v * 100).toFixed(2)}%`;
    case "multiple": return `${v.toFixed(2)}x`;
    case "number": return v.toFixed(2);
    case "pct_change": return formatChange(v);
    case "share": return `${Math.round(v * 100)}%`;
    case "days": return `${Math.round(v)} days`;
    default: return Math.round(v).toLocaleString("en-US");
  }
}

export const OUTCOME: Record<Outcome, { label: string; tone: BadgeTone; meaning: string }> = {
  VALIDATED_POSITIVE: { label: "Validated positive", tone: "success", meaning: "The test shows an improvement." },
  VALIDATED_NEGATIVE: { label: "Validated negative", tone: "danger", meaning: "The test shows a deterioration." },
  GUARDRAIL_VIOLATION: { label: "Guardrail violation", tone: "danger", meaning: "A protected metric got worse than allowed." },
  INCONCLUSIVE: { label: "Inconclusive", tone: "warning", meaning: "The test cannot tell the change from noise." },
  OBSERVATIONAL_ONLY: { label: "Observational only", tone: "neutral", meaning: "No control group, so no causal conclusion." },
};

export const STATE: Record<RoundState, string> = {
  CREATED: "Created", DATA_READY: "Data ready", ANALYZING: "Analyzing", DIAGNOSED: "Diagnosed", STRATEGY_PROPOSED: "Strategies proposed", PENDING_APPROVAL: "Waiting for approval", APPROVED: "Approved", EXECUTING: "Executing",
  OBSERVING: "Test running", EVALUATING: "Waiting for decision", COMPLETED: "Completed", REJECTED: "Rejected", FAILED: "Failed", CANCELLED: "Cancelled", INCONCLUSIVE: "Inconclusive", ROLLED_BACK: "Rolled back",
};
export const TERMINAL: RoundState[] = ["COMPLETED", "REJECTED", "CANCELLED", "INCONCLUSIVE", "ROLLED_BACK"];
export const STEPS = ["Data", "Diagnosis", "Strategy", "Approval", "Test", "Evaluation", "Decision"];

/** Index of the step in progress; STEPS.length when the round is closed. */
export function stepOf(s: RoundState): number {
  const m: Partial<Record<RoundState, number>> = { CREATED: 0, DATA_READY: 1, ANALYZING: 1, DIAGNOSED: 2, STRATEGY_PROPOSED: 3, PENDING_APPROVAL: 3, APPROVED: 4, EXECUTING: 4, FAILED: 4, OBSERVING: 5, EVALUATING: 6 };
  return m[s] ?? STEPS.length;
}

export const describeParams = (p: Params) => [p.pct ? formatChange(p.pct) : null, p.from ? `${p.from} to ${p.to}` : null].filter(Boolean).join(", ");
export const EVIDENCE: Record<string, string> = { observed_fact: "Observed fact", mathematical_attribution: "Mathematical attribution", business_hypothesis: "Business hypothesis", causally_validated_effect: "Causally validated effect" };
export const METHOD: Record<string, string> = { ab_test: "A/B test", did: "Difference-in-differences", observational: "Before and after" };
/** "Ctr" reads wrong: known abbreviations stay in capitals. */
export const metricLabel = (id: string) => (/^(cpm|ctr|cpc|cvr|cpa|aov|gmv|roas|cpi|cpl|cpql|cac|ltv|vtr|cpe)$/.test(id) ? id.toUpperCase() : pretty(id));
export const targetLabel = (t: string) => (t === "campaign" ? "whole campaign" : t);
export const pretty = (s: string) => { const t = s.replace(/_/g, " ").toLowerCase(); return t.charAt(0).toUpperCase() + t.slice(1); };
export const fmtTime = (iso: string | null) => (iso ? new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`).toLocaleString(locale(), { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) : DASH);
/** Good, bad or neutral for a change, given which direction is better. */
export const toneOf = (v: number | null | undefined, better: string) => (v == null || Math.abs(v) < 0.01 || better === "neutral" ? "text-slate-600" : v > 0 === (better === "higher") ? "text-emerald-700" : "text-rose-700");
