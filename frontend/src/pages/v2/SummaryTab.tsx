import type { RoundDetail } from "../../api/v2";
import { LinesChart } from "../../components/v2/LinesChart";
import { Table, Td } from "../../components/v2/bits";
import { Badge } from "../../components/ui/Badge";
import { Card, CardHeader } from "../../components/ui/Card";
import { CHART } from "../../lib/chartTheme";
import { fmtDate, formatChange } from "../../lib/format";
import { fmtTime, fmtUnit, pretty, toneOf } from "../../lib/v2";
import type { TabKey } from "./WorkspacePage";

const EVENT: Record<string, string> = { "round.created": "Round created", "round.pending_approval": "Ready for approval", "strategy.approved": "Strategy approved", "strategy.blocked": "Blocked by policy", "evaluation.final": "Final evaluation", "learning.updated": "Beliefs updated" };

export function SummaryTab({ round: r, go }: { round: RoundDetail; go: (n: { tab?: TabKey }) => void }) {
  const a = r.analysis;
  const kpi = a?.metrics.find((m) => m.metric_id === a.primary_kpi);
  return (
    <div className="grid items-start gap-6 xl:grid-cols-3">
      <div className="space-y-6 xl:col-span-2">
        {!a ? <Card className="px-5 py-8 text-sm text-slate-600">This round has not been analyzed yet.</Card> : <>
          {kpi && <Card><CardHeader title={`${kpi.metric_name} by day`} subtitle={`${fmtUnit(kpi.current, kpi.unit)} in the observation window, ${formatChange(kpi.change)} against ${fmtUnit(kpi.baseline, kpi.unit)} in the reference window`} />
            <div className="px-3 py-3"><LinesChart label={`${kpi.metric_name} by day`} data={a.daily} x="date" fmtX={(d) => fmtDate(String(d))} fmt={(v) => fmtUnit(v, kpi.unit)} series={[{ key: "value", name: kpi.metric_name, color: CHART.series1 }]} bands={[{ from: a.reference_window[0], to: a.reference_window[1], label: "Reference" }]} /></div></Card>}
          <Card><CardHeader title="Metrics" subtitle="Computed from summed volumes. An anomaly is a harmful change that is both large and statistically clear." />
            <Table label="Metrics" head={["Metric", ["Reference", "r"], ["Observed", "r"], ["Change", "r"], ""]}>
              {a.metrics.map((m) => <tr key={m.metric_id}><Td>{m.metric_name}</Td><Td right>{fmtUnit(m.baseline, m.unit)}</Td><Td right>{fmtUnit(m.current, m.unit)}</Td><Td right className={toneOf(m.change, m.direction_of_improvement)}>{formatChange(m.change)}</Td><Td>{m.anomalous && <Badge tone="danger">Anomaly</Badge>}</Td></tr>)}
            </Table>
          </Card>
        </>}
      </div>
      <div className="space-y-6">
        {a && <Card><CardHeader title="Incidents" subtitle="Ordered by share of the KPI change" action={<button className="text-xs font-medium text-brand-700 hover:underline" onClick={() => go({ tab: "causal" })}>See why</button>} />
          {a.incidents.length === 0 ? <p className="px-5 py-4 text-sm text-slate-600">No metric crossed its threshold.</p> : (
            <ul className="divide-y divide-slate-100">{a.incidents.map((i) => (
              <li key={i.key} className="px-5 py-3 text-sm"><div className="flex items-center justify-between gap-2"><span className="font-medium text-slate-900">{i.root_name} {formatChange(i.change)}</span><Badge tone={i.severity === "high" ? "danger" : i.severity === "medium" ? "warning" : "neutral"}>{pretty(i.severity)}</Badge></div>
                <p className="mt-1 text-slate-600">{i.mostly_mix ? "Mostly a shift in traffic mix, not performance within segments. " : ""}{i.segment ? `Concentrated in ${i.segment.dimension.replace("_", " ")} ${i.segment.value}. ` : "Spread across segments. "}{i.onset ? `Likely start ${fmtDate(i.onset)}.` : ""}</p></li>))}</ul>)}
        </Card>}
        {a && a.capability.scope === "reduced" && <Card><CardHeader title="Reduced scope" subtitle="The data does not support every analysis" /><ul className="space-y-1 px-5 py-4 text-sm text-slate-600">{a.capability.suggestions.map((s) => <li key={s}>{s}</li>)}</ul></Card>}
        <Card><CardHeader title="Audit log" subtitle="Every step of this round" />
          <ol className="max-h-96 space-y-2.5 overflow-y-auto px-5 py-4 text-xs">{[...r.audit].reverse().map((e) => <li key={e.id} className="flex justify-between gap-3"><span className="text-slate-800">{EVENT[e.event] ?? pretty(e.event.replace("round.", "").replace(".", " "))}<span className="text-slate-500"> by {e.actor}</span></span><time className="shrink-0 text-slate-400">{fmtTime(e.created_at)}</time></li>)}</ol>
        </Card>
      </div>
    </div>
  );
}
