import { useState } from "react";
import { useV2, type CampaignDetail, type Comparison, type Tested } from "../../api/v2";
import { LinesChart } from "../../components/v2/LinesChart";
import { Interval, OutcomeBadge, StateBadge, Table, Td } from "../../components/v2/bits";
import { Card, CardHeader } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { Select } from "../../components/ui/Select";
import { CHART } from "../../lib/chartTheme";
import { formatChange } from "../../lib/format";
import { describeParams, fmtUnit, pretty, targetLabel, toneOf } from "../../lib/v2";
import type { TabKey } from "./WorkspacePage";

export function TimelineTab({ campaign: c, go }: { campaign: CampaignDetail; go: (n: { tab?: TabKey; round?: number }) => void }) {
  const ts = c.timeline, k = c.conclusions;
  const max = Math.max(0.1, ...ts.flatMap((t) => [Math.abs(t.effect?.ci_low ?? 0), Math.abs(t.effect?.ci_high ?? 0), Math.abs(t.effect?.lift ?? 0)]));
  const pts = ts.filter((t) => t.kpi);
  return (
    <div className="space-y-6">
      {pts.length > 1 && <Card><CardHeader title={`${c.primary_kpi} at the start of each round`} subtitle="Observed level before that round's test. It includes market drift and creative ageing, so it is not the effect of the strategies." />
        <div className="px-3 py-3"><LinesChart height={200} label="KPI by round" x="round" fmtX={(v) => `Round ${v}`} fmt={(v) => fmtUnit(v, pts[0].kpi!.unit)} data={pts.map((t) => ({ round: t.round_number, value: t.kpi!.value, reference: t.kpi!.reference }))} series={[{ key: "value", name: "Observed", color: CHART.series1 }, { key: "reference", name: "Reference window", color: CHART.comparison, dash: "4 3" }]} /></div></Card>}
      <Card><CardHeader title="Rounds" subtitle={k.note} />
        <Table label="Rounds" head={["Round", "Finding", "Change tested", "Effect on KPI (95% interval)", "Result", "Decision"]}>
          {ts.map((t) => (
            <tr key={t.id}>
              <Td className="whitespace-nowrap"><button className="font-medium text-brand-700 hover:underline" onClick={() => go({ tab: "workspace", round: t.round_number })}>Round {t.round_number}</button><div className="mt-0.5 text-xs text-slate-500">{t.kpi ? `${fmtUnit(t.kpi.value, t.kpi.unit)} (${formatChange(t.kpi.vs_reference)})` : ""}</div></Td>
              <Td>{t.incidents.length ? t.incidents.map((i) => <div key={i.key}>{i.root_name} {formatChange(i.change)}{i.segment ? `, ${i.segment.value}` : ""}</div>) : t.kpi ? "No anomaly" : ""}</Td>
              <Td>{t.strategy ? <>{t.strategy.label}<div className="text-xs text-slate-500">{[targetLabel(t.strategy.target), describeParams(t.strategy.params)].filter(Boolean).join(", ")}</div></> : t.kind === "baseline" ? "None, observation only" : "None"}</Td>
              <Td className="min-w-[13rem]">{t.effect && <><Interval lift={t.effect.lift} lo={t.effect.ci_low} hi={t.effect.ci_high} max={max} /><div className="tabular text-xs text-slate-500">{formatChange(t.effect.lift)} ({formatChange(t.effect.ci_low)} to {formatChange(t.effect.ci_high)})</div></>}</Td>
              <Td>{t.outcome ? <OutcomeBadge outcome={t.outcome} /> : <StateBadge state={t.state} />}</Td>
              <Td>{t.decision === "rollout" ? "Kept" : t.decision === "rollback" ? <span className="whitespace-nowrap">Rolled back</span> : t.decision === "none" ? "No change" : "Pending"}</Td>
            </tr>))}
        </Table>
      </Card>
      <Card><CardHeader title="What the rounds show" subtitle={k.next_step} />
        <div className="grid gap-6 px-5 py-4 text-sm md:grid-cols-3"><Group title="Worked" rows={k.worked} /><Group title="Failed" rows={k.failed} /><Group title="Not proven" rows={k.unverified} /></div>
        {(k.conflicts.length > 0 || k.repeated_failures.length > 0) && <p className="border-t border-slate-100 px-5 py-3 text-sm text-slate-600">{k.conflicts.length > 0 && `Conflicting results: ${k.conflicts.map(pretty).join("; ")}. `}{k.repeated_failures.length > 0 && `Failed more than once: ${k.repeated_failures.map(pretty).join("; ")}.`}</p>}
      </Card>
      {pts.length > 1 && <Compare c={c} numbers={pts.map((t) => t.round_number)} />}
    </div>
  );
}

const Group = ({ title, rows }: { title: string; rows: Tested[] }) => (
  <div><h4 className="font-medium text-slate-900">{title}</h4>{rows.length === 0 ? <p className="mt-1 text-slate-500">None</p> : <ul className="mt-1 space-y-1.5 text-slate-600">{rows.map((m) => <li key={m.round_number}>Round {m.round_number}: {m.label}, {targetLabel(m.target)} <span className="tabular">({formatChange(m.lift)})</span></li>)}</ul>}</div>
);

function Compare({ c, numbers }: { c: CampaignDetail; numbers: number[] }) {
  const [a, setA] = useState(numbers[0]);
  const [b, setB] = useState(numbers[numbers.length - 1]);
  const q = useV2<Comparison>(`/campaigns/${c.id}/compare?a=${a}&b=${b}`);
  const pick = (v: number, set: (n: number) => void, l: string) => <Select aria-label={l} value={v} onChange={(e) => set(Number(e.target.value))}>{numbers.map((n) => <option key={n} value={n}>Round {n}</option>)}</Select>;
  const d = q.data;
  return (
    <Card><CardHeader title="Compare two rounds" subtitle={d?.note} action={<div className="flex items-center gap-2 text-sm text-slate-500">{pick(a, setA, "First round")}and{pick(b, setB, "Second round")}</div>} />
      {q.error ? <div className="p-5"><ErrorState message={q.error.message} /></div> : d && <>
        <Table label="Round comparison" head={["Metric", [`Round ${d.a}`, "r"], [`Round ${d.b}`, "r"], ["Change", "r"]]}>{d.metrics.map((m) => <tr key={m.metric_id}><Td>{m.metric_name}</Td><Td right>{fmtUnit(m.a, m.unit)}</Td><Td right>{fmtUnit(m.b, m.unit)}</Td><Td right className={toneOf(m.change, m.direction_of_improvement)}>{formatChange(m.change)}</Td></tr>)}</Table>
        <p className="border-t border-slate-100 px-5 py-3 text-sm text-slate-600">Resolved: {d.resolved.join(", ") || "none"}. New: {d.new.join(", ") || "none"}. Still open: {d.persisting.join(", ") || "none"}.{!d.same_profile_version && " The business profile changed between these rounds."}</p></>}
    </Card>
  );
}
