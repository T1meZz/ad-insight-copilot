import { useV2, type ArmResult, type CampaignDetail, type RoundDetail, type Truth } from "../../api/v2";
import { LinesChart } from "../../components/v2/LinesChart";
import { Interval, OutcomeBadge, Table, Td } from "../../components/v2/bits";
import { Badge } from "../../components/ui/Badge";
import { Card, CardHeader } from "../../components/ui/Card";
import { CHART } from "../../lib/chartTheme";
import { fmtDate, formatChange } from "../../lib/format";
import { fmtUnit, METHOD, pretty } from "../../lib/v2";

const G: Record<string, ["success" | "danger" | "warning" | "neutral", string]> = { ok: ["success", "Within limit"], violated: ["danger", "Violated"], at_risk: ["warning", "Cannot rule out harm"], unknown: ["neutral", "Not measured"] };
const p = (v: number | null | undefined) => (v == null ? "n/a" : v < 0.001 ? "< 0.001" : v.toFixed(3));

export function ExperimentsTab({ round: r, campaign: c }: { round: RoundDetail; campaign: CampaignDetail }) {
  const x = r.experiment, e = r.evaluations[r.evaluations.length - 1];
  const truth = useV2<Truth>(c.source === "simulation" ? `/simulation/${c.id}/truth` : null);
  if (!x) return <Card className="px-5 py-8 text-sm text-slate-600">No test was run in this round.</Card>;
  const plan = x.plan, res = e?.result;
  const rows: ArmResult[] = res ? [res.primary, ...res.guardrails] : [];
  const max = Math.max(0.1, ...rows.flatMap((m) => [Math.abs(m.ci_low ?? 0), Math.abs(m.ci_high ?? 0)]));
  const by: Record<string, Record<string, string | number | null>> = {};
  res?.daily.forEach((d) => { (by[d.date] ??= { date: d.date })[d.arm] = d.value; });
  const t = truth.data?.effects.find((v) => v.round_number === r.round_number);
  const tm = Math.max(0.1, ...(truth.data?.effects ?? []).flatMap((v) => [v.true_lift, v.ci_low, v.ci_high].map((n) => Math.abs(n ?? 0))));
  return (
    <div className="space-y-6">
      <Card><CardHeader title="Test plan" subtitle="Fixed before the test started" action={<Badge>{METHOD[plan.method]}</Badge>} />
        <dl className="grid gap-x-8 gap-y-3 px-5 py-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <I k="Randomized by" v={plan.randomization_unit === "none" ? "Not randomized" : pretty(plan.randomization_unit)} /><I k="Start" v={r.execution?.start_date ?? "Not started"} /><I k="Duration" v={`${plan.learning_days} learning + ${plan.analysis_days} days`} /><I k="Detectable effect" v={plan.mde == null ? "Unknown" : `About ${formatChange(plan.mde).replace("+", "")}`} />
        </dl><p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">{plan.why}{r.execution?.result?.treated_geos?.length ? ` Treated regions: ${r.execution.result.treated_geos.join(", ")}.` : ""}</p></Card>
      {!res ? <Card className="px-5 py-8 text-sm text-slate-600">The test is running. No evaluation yet.</Card> : <>
        <Card><CardHeader title="Result" subtitle={res.reasons.join(" ")} action={<div className="flex gap-2">{!e.is_final && <Badge tone="warning">Interim look</Badge>}<OutcomeBadge outcome={e.outcome} /></div>} />
          <Table label="Effects" head={["Metric", ["Control", "r"], ["Changed", "r"], ["Effect", "r"], "95% interval", ["p-value", "r"], "Status"]}>
            {rows.map((m, i) => <tr key={m.metric_id}><Td className="font-medium">{m.metric_name}<div className="text-xs font-normal text-slate-500">{i ? `Guardrail, limit ${fmtUnit(m.margin ?? 0, "share")}` : "Primary KPI"}</div></Td><Td right>{fmtUnit(m.control, m.unit)}</Td><Td right>{fmtUnit(m.treatment, m.unit)}</Td><Td right>{formatChange(m.lift)}</Td><Td className="min-w-[13rem]"><Interval lift={m.lift} lo={m.ci_low} hi={m.ci_high} max={max} /><span className="tabular text-xs text-slate-500">{formatChange(m.ci_low)} to {formatChange(m.ci_high)}</span></Td><Td right>{p(m.p_value)}</Td>
              <Td>{i ? <Badge tone={G[m.status ?? "unknown"][0]}>{G[m.status ?? "unknown"][1]}</Badge> : res.statistically_significant ? (res.business_significant ? "Clear and large enough to matter" : "Clear but small") : "Not clear"}</Td></tr>)}
          </Table>
          {res.design === "geo" && <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">Control and changed show levels during the test. Regions differ to begin with, so the effect compares each group with its own past.</p>}</Card>
        <Card><CardHeader title="Can this result be trusted?" subtitle={`Evidence quality: ${res.evidence_quality}`} />
          <dl className="grid gap-x-8 gap-y-3 px-5 py-4 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <I k="Days measured" v={`${res.observed_days} of ${res.planned_days}`} /><I k="Conversions reported" v={fmtUnit(res.maturity, "share")} />
            {res.srm && <I k="Traffic split" v={res.srm.mismatch ? "Not as planned" : `As planned (${fmtUnit(res.srm.treatment_share, "ratio")} changed)`} />}
            {res.pretrend && <I k="Trends before the test" v={res.pretrend.passed ? "No divergence found" : "Diverging or not testable"} />}
            {res.primary.p_permutation != null && <I k="Permutation p-value" v={p(res.primary.p_permutation)} />}
          </dl>{res.pretrend && <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">{res.pretrend.note}</p>}</Card>
        {res.design === "geo" && res.primary.event_study?.length ? <Card><CardHeader title="Gap between changed and control regions" subtitle="Relative to the average gap before the test. Day 0 is the first measured day. Before it, the gap should stay near zero." /><div className="px-3 py-3"><LinesChart zero label="Event study" x="day" fmtX={(v) => `Day ${v}`} fmt={formatChange} data={res.primary.event_study.map((v) => ({ day: v.day, effect: v.effect, lo: v.ci_low, hi: v.ci_high }))} series={[{ key: "effect", name: "Gap", color: CHART.series1 }, { key: "lo", name: "95% lower", color: CHART.comparison, dash: "3 3" }, { key: "hi", name: "95% upper", color: CHART.comparison, dash: "3 3" }]} /></div></Card>
          : res.daily.length > 0 && <Card><CardHeader title={`${res.primary.metric_name} by day`} subtitle="The first days are the learning period and are not counted. The last days still miss late conversions in both groups." /><div className="px-3 py-3"><LinesChart label="Daily results by arm" x="date" fmtX={(d) => fmtDate(String(d))} fmt={(v) => fmtUnit(v, res.primary.unit)} data={Object.values(by)} series={[{ key: "treatment", name: "Changed", color: CHART.series1 }, { key: "control", name: "Control", color: CHART.comparison }]} /></div></Card>}
        {t && <Card><CardHeader title="Estimate against the simulated truth" subtitle={truth.data!.note} action={<Badge tone="warning">Simulation ground truth</Badge>} /><div className="grid items-center gap-6 px-5 py-4 text-sm sm:grid-cols-2"><Interval lift={t.estimate} lo={t.ci_low} hi={t.ci_high} truth={t.true_lift} max={tm} /><p className="text-slate-600">Estimate {formatChange(t.estimate)}, true effect {formatChange(t.true_lift)} (dark bar). The interval {t.covered ? "contains" : "misses"} the true effect.</p></div></Card>}
      </>}
    </div>
  );
}
const I = ({ k, v }: { k: string; v: string }) => <div><dt className="text-xs text-slate-500">{k}</dt><dd className="mt-0.5 text-slate-900">{v}</dd></div>;
