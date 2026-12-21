import { useState } from "react";
import type { Drill, RoundDetail, Unit } from "../../api/v2";
import { MetricGraph } from "../../components/v2/MetricGraph";
import { OutcomeBadge, Table, Td } from "../../components/v2/bits";
import { Badge } from "../../components/ui/Badge";
import { Card, CardHeader } from "../../components/ui/Card";
import { Select } from "../../components/ui/Select";
import { fmtDate, formatChange } from "../../lib/format";
import { EVIDENCE, fmtUnit, METHOD, pretty, targetLabel } from "../../lib/v2";

export function CausalTab({ round: r }: { round: RoundDetail }) {
  const a = r.analysis, p = r.proposal;
  const [key, setKey] = useState("I1");
  const [dim, setDim] = useState<string | null>(null);
  if (!a) return <Card className="px-5 py-8 text-sm text-slate-600">Analyze this round first.</Card>;
  const inc = a.incidents.find((i) => i.key === key) ?? a.incidents[0];
  const hyps = (p?.hypotheses ?? []).filter((h) => inc && h.incident === inc.key);
  const names = Object.fromEntries(a.metrics.map((m) => [m.metric_id, m.metric_name]));
  const kpi = a.metrics.find((m) => m.metric_id === a.primary_kpi);
  const facts = p?.facts ?? [];
  const cited = (ids: string[]) => ids.map((id) => facts.find((f) => f.id === id)).filter(Boolean).map((f) => `${f!.id}: ${f!.label} = ${f!.display}`);
  const final = r.evaluations.find((e) => e.is_final);
  const tested = r.strategies.find((s) => s.approval_status === "approved");
  const dims = inc ? Object.keys(inc.drilldown) : [];
  const d = inc?.drilldown[dim && dims.includes(dim) ? dim : inc.segment?.dimension ?? dims[0]];
  const top = Math.max(1e-9, ...(a.attribution?.drivers ?? []).map((x) => Math.abs(x.contribution)));
  return (
    <div className="space-y-6">
      <Card><CardHeader title="Metric graph" subtitle="Drivers on the left, outcomes on the right. Select a metric to trace it." /><MetricGraph graph={a.graph} incidents={a.incidents} hypotheses={p?.hypotheses ?? []} />
        {a.identity_problems.length > 0 && <p className="border-t border-slate-100 px-5 py-3 text-sm text-amber-800">The formula does not reproduce {a.identity_problems.map((x) => names[x]).join(", ")} on this data, so it was not decomposed. Check that the definitions match.</p>}</Card>
      {a.attribution && kpi && (
        <Card><CardHeader title={`Where the ${kpi.metric_name} change came from`} subtitle={`${fmtUnit(a.attribution.baseline, kpi.unit)} to ${fmtUnit(a.attribution.current, kpi.unit)}. Arithmetic attribution: it shows which driver moved the KPI, not why the driver moved.`} />
          <Table label="KPI attribution" head={["Driver", ["Its change", "r"], "Contribution", ["", "r"], ["Share", "r"], ["Range by order", "r"]]}>
            {a.attribution.drivers.map((x) => (
              <tr key={x.metric_id}><Td>{x.metric_name}</Td><Td right>{formatChange(x.change)}</Td>
                <Td className="min-w-[12rem]"><div className="relative h-4"><span className="absolute inset-y-0 left-1/2 w-px bg-slate-300" /><span className="absolute top-0.5 h-3 bg-[#257de0]" style={{ width: `${(Math.abs(x.contribution) / top) * 50}%`, [x.contribution < 0 ? "right" : "left"]: "50%" }} /></div></Td>
                <Td right>{x.contribution > 0 ? "+" : "-"}{fmtUnit(Math.abs(x.contribution), kpi.unit)}</Td><Td right>{x.share == null ? "n/a" : fmtUnit(x.share, "share")}</Td><Td right className="whitespace-nowrap text-xs text-slate-500">{x.min_marginal.toFixed(2)} to {x.max_marginal.toFixed(2)}</Td></tr>))}
          </Table>
          <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">{a.attribution.method}. The range shows how the contribution would vary if drivers were changed one at a time in different orders.</p></Card>)}
      {inc && (
        <Card><CardHeader title="Causal chain" subtitle="Each step states what kind of evidence supports it" action={a.incidents.length > 1 ? <Select aria-label="Incident" value={inc.key} onChange={(e) => setKey(e.target.value)}>{a.incidents.map((i) => <option key={i.key} value={i.key}>{i.root_name}</option>)}</Select> : undefined} />
          <ol className="px-5 py-4">
            <Link kind="Observed fact">{inc.root_name} moved {formatChange(inc.change)}, from {fmtUnit(inc.baseline, inc.unit)} to {fmtUnit(inc.current, inc.unit)}{inc.onset ? `, likely from ${fmtDate(inc.onset)}` : ""}.</Link>
            <Link kind="Mathematical attribution">{inc.path.length > 1 ? `Path: ${inc.path.map((x) => names[x]).join(" → ")}. ` : ""}{inc.kpi_share != null ? `It accounts for ${fmtUnit(inc.kpi_share, "share")} of the ${kpi?.metric_name} change. ` : ""}{inc.segment ? `The change is concentrated in ${inc.segment.dimension.replace("_", " ")} ${inc.segment.value}.` : "It is spread across segments."}</Link>
            {hyps.length === 0 && <Link kind="Business hypothesis" dashed>None yet. Hypotheses are written when strategies are proposed.</Link>}
            {hyps.map((h) => (
              <Link key={h.title} kind="Business hypothesis" dashed><span className="font-medium">{h.title}</span> ({h.confidence} confidence). {h.explanation}
                <dl className="mt-2 grid gap-x-6 gap-y-1 text-xs text-slate-600 sm:grid-cols-[9rem_1fr]"><dt>Evidence</dt><dd>{cited(h.evidence).join("; ") || h.evidence.join(", ")}</dd><dt>Other explanations</dt><dd>{h.alternative_explanations.join("; ")}</dd><dt>Missing evidence</dt><dd>{h.missing_evidence.join("; ")}</dd></dl></Link>))}
            {tested && <Link kind={final && ["VALIDATED_POSITIVE", "VALIDATED_NEGATIVE", "GUARDRAIL_VIOLATION"].includes(final.outcome) ? "Causally validated effect" : "Test"} dashed={!final} last>{tested.label} on {targetLabel(tested.target_entity)}, method: {METHOD[tested.evaluation_plan.method]}. {final ? <><OutcomeBadge outcome={final.outcome} /> <span className="tabular">{formatChange(final.result.primary.lift)}</span> on the primary KPI. This validates the effect of the change, not the hypothesis about the cause.</> : "No final result yet."}</Link>}
          </ol></Card>)}
      {inc && d && <DrillCard d={d} unit={inc.unit} name={inc.root_name} dims={dims} onDim={setDim} />}
      {facts.length > 0 && <Card><CardHeader title="Fact pack" subtitle="The only numbers the model may use" /><div className="max-h-96 overflow-y-auto"><Table label="Facts" head={["ID", "Fact", ["Value", "r"], "Evidence type", "Calculation"]}>{facts.map((f) => <tr key={f.id}><Td>{f.id}</Td><Td>{f.label}</Td><Td right>{f.display}</Td><Td>{EVIDENCE[f.evidence_type]}</Td><Td className="font-mono text-xs">{f.calculation_method}</Td></tr>)}</Table></div></Card>}
    </div>
  );
}

const Link = ({ kind, children, dashed, last }: { kind: string; children: React.ReactNode; dashed?: boolean; last?: boolean }) => (
  <li className={`relative ml-1 border-l-2 pb-5 pl-5 text-sm text-slate-800 last:pb-0 ${dashed ? "border-dashed" : ""} border-slate-300`}><span className={`absolute -left-[7px] top-1 h-3 w-3 rounded-full border-2 border-slate-500 ${dashed ? "bg-white" : "bg-slate-500"}`} />
    <div className="mb-1"><Badge tone={dashed ? "neutral" : last ? "success" : "brand"}>{kind}</Badge></div>{children}</li>);

function DrillCard({ d, unit, name, dims, onDim }: { d: Drill; unit: Unit; name: string; dims: string[]; onDim: (d: string) => void }) {
  return (
    <Card><CardHeader title={`${name} by segment`} subtitle={d.mostly_mix ? "Most of the change comes from a different traffic mix, not from performance within segments." : "Most of the change happened within segments, not through traffic mix."} action={<Select aria-label="Dimension" value={d.dimension} onChange={(e) => onDim(e.target.value)}>{dims.map((x) => <option key={x} value={x}>{pretty(x)}</option>)}</Select>} />
      <Table label="Segments" head={[pretty(d.dimension), ["Reference", "r"], ["Observed", "r"], ["Traffic share", "r"], ["Within segment", "r"], ["Traffic mix", "r"], ["Share of change", "r"]]}>
        {d.segments.map((s) => <tr key={s.segment}><Td>{s.segment}</Td><Td right>{fmtUnit(s.baseline_rate, unit)}</Td><Td right>{fmtUnit(s.current_rate, unit)}</Td><Td right>{fmtUnit(s.baseline_share, "share")} to {fmtUnit(s.current_share, "share")}</Td><Td right>{fmtUnit(s.rate_effect, unit)}</Td><Td right>{fmtUnit(s.mix_effect, unit)}</Td><Td right>{s.share_of_change == null ? "n/a" : fmtUnit(s.share_of_change, "share")}</Td></tr>)}
      </Table></Card>);
}
