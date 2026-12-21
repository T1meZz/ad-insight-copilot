import { Download, Upload } from "lucide-react";
import { useState } from "react";
import { useV2, useV2Action, type Benchmark, type DiagSummary, type Rate } from "../../api/v2";
import { BusyButton, Field, inputCls, Table, Td } from "../../components/v2/bits";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { Modal } from "../../components/ui/Modal";
import { PageHeader } from "../../components/ui/PageHeader";
import { Select } from "../../components/ui/Select";
import { Skeleton } from "../../components/ui/Skeleton";
import { formatChange } from "../../lib/format";

const NAMES: Record<string, string> = { root_cause: "Correct root cause", segment: "Correct segment", onset_within_2_days: "Start date within 2 days", action_fits_cause: "Action fits the cause", no_false_alarm: "No false alarm", missing_data_awareness: "Notices missing data", numeric_accuracy: "KPI change correct", no_unsupported_causal_claim: "No unsupported causal claim" };
const pct = (v: number) => `${(v * 100).toFixed(v === 1 || v === 0 ? 0 : 1)}%`;
const R = ({ r }: { r?: Rate | null }) => (r ? <><span className="text-slate-900">{pct(r.value)}</span><div className="text-xs text-slate-500">{r.correct}/{r.n} ({pct(r.ci_low)} to {pct(r.ci_high)})</div></> : <span className="text-slate-400">Not measured</span>);

export default function BenchmarkPage() {
  const q = useV2<Benchmark>("/benchmark");
  const run = useV2Action();
  const [importing, setImporting] = useState(false);
  const d = q.data, f = d?.full_run;
  const cols: [string, string, DiagSummary | null][] = d ? [...d.systems.map((s) => [s.key, s.name, s.run?.summary ?? (s.key === "C" ? f?.diagnosis.C ?? null : null)] as [string, string, DiagSummary | null]), ["ref", "Fixed rule (reference, not an agent)", f?.diagnosis.naive_rule_reference ?? null]] : [];
  return (
    <>
      <PageHeader title="Benchmark Center" description="Results on synthetic cases with known answers. Systems that have not been run are marked as not evaluated."
        actions={<><a className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-slate-700 ring-1 ring-inset ring-slate-300 hover:bg-slate-50" href="/api/v2/benchmark/bundle"><Download className="h-4 w-4" />Task files</a><Button onClick={() => setImporting(true)}><Upload className="h-4 w-4" />Import answers</Button><BusyButton variant="primary" busy={run.isPending} onClick={() => run.mutate({ path: "/benchmark/run" })}>Run AdInsight</BusyButton></>} />
      {(q.error || run.error) && <div className="mb-4"><ErrorState message={(q.error ?? run.error)!.message} /></div>}
      {!d ? <Skeleton className="h-64" /> : <div className="space-y-6">
        <Card><CardHeader title="Diagnosis" subtitle="Share of cases answered correctly, with a 95% interval" />
          <Table label="Diagnosis benchmark" head={["Measure", ...cols.map(([, n]) => n)]}>
            <tr><Td>Status</Td>{cols.map(([k, , s]) => <Td key={k}>{s ? <Badge tone="success">{d.systems.find((x) => x.key === k)?.run?.source === "imported" ? "Imported" : "Run"}, {s.cases} cases</Badge> : <Badge>Not evaluated</Badge>}</Td>)}</tr>
            {Object.entries(NAMES).map(([m, n]) => <tr key={m}><Td>{n}</Td>{cols.map(([k, , s]) => <Td key={k}>{s ? <R r={s.metrics[m]} /> : ""}</Td>)}</tr>)}
          </Table>
          <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">The cases come from this project's own simulator, so they fit AdInsight's assumptions. High scores here do not predict accuracy on real accounts. {f && `Full run: ${f.generated_at.slice(0, 10)}, ${f.llm}, seed ${f.diagnosis.config.seed}.`}</p></Card>
        {f && <Card><CardHeader title="Does memory help over several rounds?" subtitle={`${f.multi_round.config.rounds} rounds in each simulated market. Gain is measured against taking no action in the same market.`} />
          {Object.entries(f.multi_round.scenarios).map(([k, s]) => <div key={k}><h4 className="border-t border-slate-100 px-5 pt-4 text-sm font-medium text-slate-900">{s.label}</h4>
            <Table label={s.label} head={["Policy", ["KPI gain (95% interval)", "r"], ["Tests", "r"], ["Validated", "r"], ["Harmful", "r"], ["Unproductive repeats", "r"]]}>{Object.entries(s.policies).filter(([p]) => p !== "do_nothing").map(([p, v]) => <tr key={p}><Td>{v.label}</Td><Td right>{formatChange(v.kpi_gain)} ({formatChange(v.ci_low)} to {formatChange(v.ci_high)})</Td><Td right>{v.tests}</Td><Td right>{v.validated}</Td><Td right>{v.harmful_tests}</Td><Td right>{v.unproductive_repeats}</Td></tr>)}</Table>
            {s.memory_vs_no_memory && <p className="px-5 pb-4 text-sm text-slate-600">{s.memory_vs_no_memory.ci_low === 0 && s.memory_vs_no_memory.ci_high === 0 ? "Memory made no difference here: both versions chose the same actions." : `Memory changed the final KPI by ${formatChange(s.memory_vs_no_memory.kpi_difference)} (${formatChange(s.memory_vs_no_memory.ci_low)} to ${formatChange(s.memory_vs_no_memory.ci_high)}) in ${s.memory_vs_no_memory.pairs} paired markets.${s.memory_vs_no_memory.ci_low < 0 && s.memory_vs_no_memory.ci_high > 0 ? " The interval includes zero, so a KPI benefit is not proven." : ""}`}</p>}</div>)}</Card>}
        {f && <Card><CardHeader title="Can the evaluation engine be trusted?" subtitle={`${f.evaluation_engine.experiments} simulated tests compared with their true effect`} />
          <Table label="Evaluation engine" head={["Measure", "A/B test", "Difference-in-differences", "Target"]}>{([["ci_coverage", "95% interval contains the true effect", "95%"], ["false_positive_rate", "Effect reported when there is none", "5%"], ["conclusive_rate", "Real effects that got a clear result", "Higher is better"], ["wrong_direction_rate", "Clear result in the wrong direction", "0%"]] as const).map(([k, n, t]) => <tr key={k}><Td>{n}</Td><Td><R r={f.evaluation_engine.ab[k]} /></Td><Td><R r={f.evaluation_engine.geo[k]} /></Td><Td>{t}</Td></tr>)}</Table></Card>}
        <Card><CardHeader title="Human rubric" subtitle="For blind ratings of written output. No ratings have been collected." /><Table label="Human rubric" head={["Item", "Scale", "Highest score means"]}>{d.rubric.map((r) => <tr key={r.item}><Td>{r.item}</Td><Td>{r.scale}</Td><Td>{r.guide.replace("5: ", "")}</Td></tr>)}</Table></Card>
      </div>}
      {importing && <ImportDialog onClose={() => setImporting(false)} />}
    </>
  );
}

function ImportDialog({ onClose }: { onClose: () => void }) {
  const act = useV2Action();
  const [f, setF] = useState({ system: "A", agent: "", operator: "", run_date: new Date().toISOString().slice(0, 10) });
  const [answers, setAnswers] = useState<unknown[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const read = async (file?: File) => { if (!file) return; try { const j = JSON.parse(await file.text()); if (!Array.isArray(j)) throw new Error(); setAnswers(j); setErr(null); } catch { setAnswers(null); setErr("The file must contain a JSON list of answers."); } };
  return (
    <Modal open onClose={onClose} title="Import answers from another agent" footer={<><Button onClick={onClose}>Cancel</Button><BusyButton variant="primary" busy={act.isPending} disabled={!answers || !f.agent.trim() || !f.operator.trim()} onClick={() => act.mutate({ path: "/benchmark/import", body: { ...f, answers } }, { onSuccess: onClose })}>Score and save</BusyButton></>}>
      <div className="space-y-4">
        <p className="text-sm text-slate-600">Import only answers that the agent really produced from the task files. They are scored with the same rules and stay labelled as imported.</p>
        {(err || act.error) && <ErrorState message={err ?? act.error!.message} />}
        <Field label="System"><Select className="w-full" value={f.system} onChange={(e) => setF({ ...f, system: e.target.value })}><option value="A">General agent + standard prompt</option><option value="B">General agent + advertising skill</option></Select></Field>
        <Field label="Agent and model"><input className={inputCls} value={f.agent} onChange={(e) => setF({ ...f, agent: e.target.value })} /></Field>
        <div className="grid grid-cols-2 gap-3"><Field label="Run date"><input type="date" className={inputCls} value={f.run_date} onChange={(e) => setF({ ...f, run_date: e.target.value })} /></Field><Field label="Who ran it"><input className={inputCls} value={f.operator} onChange={(e) => setF({ ...f, operator: e.target.value })} /></Field></div>
        <Field label="Answers (answers.json)" hint={answers ? `${answers.length} answers` : undefined}><input type="file" accept=".json" onChange={(e) => read(e.target.files?.[0])} className="text-sm" /></Field>
      </div>
    </Modal>);
}
