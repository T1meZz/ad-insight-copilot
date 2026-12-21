import { GraduationCap } from "lucide-react";
import { useState } from "react";
import { useV2, useV2Action, type BanditResult, type Learning } from "../../api/v2";
import { LinesChart } from "../../components/v2/LinesChart";
import { BusyButton, OutcomeBadge, Table, Td } from "../../components/v2/bits";
import { Badge } from "../../components/ui/Badge";
import { Card, CardHeader } from "../../components/ui/Card";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorState } from "../../components/ui/ErrorState";
import { PageHeader } from "../../components/ui/PageHeader";
import { Skeleton } from "../../components/ui/Skeleton";
import { formatChange } from "../../lib/format";
import { describeParams, METHOD, metricLabel, pretty, targetLabel } from "../../lib/v2";

export default function LearningPage() {
  const q = useV2<Learning>("/learning");
  const d = q.data;
  return (
    <>
      <PageHeader title="Learning Center" description="What tests have proven about each strategy. Only validated results change a belief. No language model is retrained." />
      {q.error ? <ErrorState message={q.error.message} onRetry={() => q.refetch()} /> : !d ? <Skeleton className="h-64" /> : (
        <div className="space-y-6">
          <Card><CardHeader title="Success beliefs" subtitle={`Chance that a strategy improves the primary KPI, with a 90% interval. Version ${d.versions.length}.`} />
            {d.beliefs.length === 0 ? <EmptyState icon={GraduationCap} title="Nothing learned yet" description="Finish a round with a test and its result will appear here." /> : (
              <Table label="Success beliefs" head={["Strategy", "Business", "Used against", "Size", "Belief", ["Worked", "r"], ["Failed", "r"], ["Not counted", "r"]]}>
                {d.beliefs.map((b, i) => <tr key={i}><Td className="font-medium">{d.labels[b.action_type]}</Td><Td>{pretty(b.business_type)}</Td><Td>{b.trigger_metric === "none" ? "No incident" : metricLabel(b.trigger_metric)}</Td><Td>{pretty(b.param_bucket)}</Td>
                  <Td className="min-w-[12rem]"><div className="relative mt-2 h-1 rounded bg-slate-200" role="img" aria-label={`${Math.round(b.mean * 100)}%, interval ${Math.round(b.ci_low * 100)}% to ${Math.round(b.ci_high * 100)}%`}><span className="absolute h-1 rounded bg-[#257de0]/40" style={{ left: `${b.ci_low * 100}%`, width: `${(b.ci_high - b.ci_low) * 100}%` }} /><span className="absolute -top-1 h-3 w-3 -translate-x-1/2 rounded-full bg-[#257de0] ring-2 ring-white" style={{ left: `${b.mean * 100}%` }} /></div><span className="tabular text-xs text-slate-500">{Math.round(b.mean * 100)}% ({Math.round(b.ci_low * 100)} to {Math.round(b.ci_high * 100)})</span></Td>
                  <Td right>{b.successes}</Td><Td right>{b.failures}</Td><Td right>{b.not_counted}</Td></tr>)}
              </Table>)}
          </Card>
          {d.memory.length > 0 && <Card><CardHeader title="Strategy memory" subtitle="One row per finished test. Inconclusive and observational results are kept but not counted." />
            <Table label="Strategy memory" head={["Campaign", "Strategy", ["Effect", "r"], "Method", "Result", "Counted"]}>
              {d.memory.map((m) => <tr key={m.id}><Td>{m.campaign_name}<div className="text-xs text-slate-500">Round {m.round_number}</div></Td><Td>{d.labels[m.action_type]}<div className="text-xs text-slate-500">{[targetLabel(m.target_entity), describeParams(m.params)].filter(Boolean).join(", ")}</div></Td><Td right>{formatChange(m.lift)}</Td><Td>{METHOD[m.method]}</Td><Td><OutcomeBadge outcome={m.outcome} /></Td><Td>{m.counted ? "Yes" : "No"}</Td></tr>)}
            </Table></Card>}
          <Bandit />
        </div>)}
    </>
  );
}

const COLORS = ["#257de0", "#9ca3af", "#9ca3af", "#9ca3af"], DASH = [undefined, undefined, "6 3", "2 3"];
function Bandit() {
  const run = useV2Action<BanditResult>();
  const [drift, setDrift] = useState(false);
  const d = run.data;
  const name = (p: string) => ({ thompson: "Thompson sampling", greedy: "Always best so far", fixed: "One fixed strategy", random: "Random" })[p] ?? p;
  return (
    <Card><CardHeader title="Contextual bandit prototype" subtitle="Compares ways to choose strategies in a synthetic environment. It does not choose strategies for campaigns." action={<div className="flex items-center gap-3"><Badge tone="warning">Experimental, simulation</Badge><label className="flex items-center gap-1.5 text-xs text-slate-600"><input type="checkbox" checked={drift} onChange={(e) => setDrift(e.target.checked)} />Market changes halfway</label><BusyButton size="sm" busy={run.isPending} onClick={() => run.mutate({ path: "/learning/simulate", body: { drift } })}>Run simulation</BusyButton></div>} />
      {run.error && <div className="p-5"><ErrorState message={run.error.message} /></div>}
      {d && <div className="grid gap-6 px-5 py-4 xl:grid-cols-3">
        <div className="xl:col-span-2"><LinesChart label="Cumulative regret" x="round" fmt={(v) => (v == null ? "" : v.toFixed(1))} fmtX={(v) => `${v}`} data={d.policies[0].curve.map((p, i) => ({ round: p.round, ...Object.fromEntries(d.policies.map((q) => [q.policy, q.curve[i].regret])) }))} series={d.policies.map((p, i) => ({ key: p.policy, name: name(p.policy), color: COLORS[i], dash: DASH[i] }))} /><p className="px-2 pt-2 text-xs text-slate-500">{d.note}</p></div>
        <div className="space-y-4 text-sm"><table className="w-full"><thead><tr className="text-left text-xs text-slate-500"><th className="py-1 font-medium">Policy</th><th className="py-1 text-right font-medium">Final regret (95% interval)</th></tr></thead><tbody>{d.policies.map((p) => <tr key={p.policy} className="border-t border-slate-100"><td className="py-1.5">{name(p.policy)}</td><td className="tabular py-1.5 text-right">{p.final_regret.toFixed(1)} ({p.ci_low.toFixed(1)} to {p.ci_high.toFixed(1)})</td></tr>)}</tbody></table>
          <p className="text-slate-600">Offline evaluation of a new policy from {d.offline.logged_decisions.toLocaleString()} logged random decisions. True value {d.offline.true_value.toFixed(3)}: {d.offline.estimates.map((e) => `${e.estimator} ${e.value.toFixed(3)}`).join(", ")}.</p></div>
      </div>}
    </Card>);
}
