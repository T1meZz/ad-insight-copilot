import { FlaskConical, Loader2, Play, Trash2, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { useDeleteEval, useEvalRun, useEvalRuns, useStartEval } from "../api/hooks";
import type { EvalResultOut, EvalRunOut, SuiteSummary } from "../api/types";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card, CardHeader } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { PageHeader } from "../components/ui/PageHeader";
import { Select } from "../components/ui/Select";
import { useDatasetContext } from "../context/DatasetContext";
import { cn } from "../lib/cn";

const pct = (v: unknown, d = 1) => (typeof v === "number" ? `${(v * 100).toFixed(d)}%` : "—");
const ms = (v: unknown) => (typeof v === "number" ? (v >= 1000 ? `${(v / 1000).toFixed(2)} s` : `${v.toFixed(v < 10 ? 1 : 0)} ms`) : "—");
const num = (v: unknown) => (typeof v === "number" ? v.toLocaleString() : v == null ? "—" : String(v));
type Obj = Record<string, unknown>;
const get = (o: unknown, ...path: string[]): unknown => path.reduce<unknown>((x, k) => (x && typeof x === "object" ? (x as Obj)[k] : undefined), o);

const SUITE_TITLES: Record<string, string> = {
  numeric_accuracy: "Numeric accuracy", anomaly_detection: "Anomaly detection", factual_consistency: "Factual consistency",
  recommendation_validity: "Recommendation validity", latency: "Generation latency", retrieval: "Knowledge-base retrieval",
};

function Row({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="flex items-baseline justify-between gap-3 py-1 text-xs" title={hint}>
      <dt className="text-slate-500">{label}</dt><dd className="tabular font-medium text-slate-900">{value}</dd>
    </div>
  );
}

function SuiteCard({ name, s, headline, sub, rows, note }: {
  name: string; s: SuiteSummary | undefined; headline: string; sub: string; rows: [string, string, string?][]; note?: string;
}) {
  return (
    <Card className="flex flex-col" >
      <div className="border-b border-slate-100 px-5 py-3">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-900">{SUITE_TITLES[name]}</h3>
          {s?.seconds != null && <span className="text-[11px] text-slate-400">{s.seconds}s</span>}
        </div>
      </div>
      <div className="flex-1 px-5 py-4" data-testid={`suite-${name}`}>
        {!s ? <p className="text-sm text-slate-400">Not run.</p>
          : s.error ? <ErrorState message={s.error} />
          : s.skipped ? <p className="text-sm text-slate-500">Skipped: {s.skipped}</p>
          : (
            <>
              <div className="tabular text-3xl font-semibold tracking-tight text-slate-900">{headline}</div>
              <div className="mb-3 text-xs text-slate-500">{sub}</div>
              <dl className="divide-y divide-slate-100">{rows.map(([l, v, h]) => <Row key={l} label={l} value={v} hint={h} />)}</dl>
              {note && <p className="mt-3 text-[11px] leading-snug text-slate-400">{note}</p>}
            </>
          )}
      </div>
    </Card>
  );
}

function Scorecards({ run }: { run: EvalRunOut }) {
  const S = run.summary?.suites ?? {};
  const na = S.numeric_accuracy, ad = S.anomaly_detection, fc = S.factual_consistency, rv = S.recommendation_validity, la = S.latency, re = S.retrieval;
  return (
    <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
      <SuiteCard name="numeric_accuracy" s={na} headline={pct(get(na, "numeric_accuracy"))} sub="of numbers in AI output match computed facts"
        rows={[["Numbers in output", num(get(na, "numbers_total"))], ["…via fact placeholders", num(get(na, "via_placeholders"))],
          ["…typed as text and checked", num(get(na, "typed_numbers_checked"))], ["Typed numbers not matching a fact", num(get(na, "typed_number_violations"))],
          ["Passed validation on 1st attempt", pct(get(na, "first_attempt_validation_pass_rate"))], ["Usable outputs", num(get(na, "usable_outputs"))],
          ["…of which in the report narrative", num(get(na, "report_narrative", "total"))]]} />
      <SuiteCard name="anomaly_detection" s={ad} headline={pct(get(ad, "recall"), 0)} sub="of injected anomalies detected (demo seed)"
        rows={[["Precision (incidents)", pct(get(ad, "precision"), 0)], ["F1", pct(get(ad, "f1"), 0)], ["False-positive incidents", num(get(ad, "false_positive_incidents"))],
          ["Root cause correct", num(get(ad, "root_cause_correct"))], [`Held-out seeds ${(get(ad, "held_out_seeds") as number[] | undefined)?.join(", ") ?? ""}: recall`, pct(get(ad, "held_out_recall"), 0)],
          ["Held-out precision", pct(get(ad, "held_out_precision"), 1)]]} note={get(ad, "note") as string} />
      <SuiteCard name="factual_consistency" s={fc} headline={pct(get(fc, "citation_validity"))} sub="of cited evidence IDs exist in the inputs"
        rows={[["Hypotheses citing ≥1 fact", pct(get(fc, "grounded_hypotheses"))], ["Direction contradictions", `${num(get(fc, "contradictions"))} in ${num(get(fc, "sentences_checked"))} sentences`],
          ["Contradiction rate", pct(get(fc, "contradiction_rate"))], ["Knowledge-base citations", num(get(fc, "kb_citations"))]]}
        note={get(fc, "llm_judge") as string} />
      <SuiteCard name="recommendation_validity" s={rv} headline={pct(get(rv, "rule_pass_rate"))} sub={`of ${num(get(rv, "recommendations"))} recommendations pass all rule checks`}
        rows={[...Object.entries((get(rv, "rule_breakdown") as Obj) ?? {}).map(([k, v]) => [k.replace(/_/g, " "), pct(v, 0)] as [string, string]),
          ["Expected category ranked first", pct(get(rv, "category_hit_at_1"), 0)], ["Expected category anywhere", pct(get(rv, "category_hit_any"), 0)],
          ["Human acceptance", get(rv, "human_acceptance_rate") == null ? `— (${num(get(rv, "human_decisions"))} reviews)` : `${pct(get(rv, "human_acceptance_rate"), 0)} of ${num(get(rv, "human_decisions"))}`]]}
        note={get(rv, "note") as string} />
      <SuiteCard name="latency" s={la} headline={ms(get(la, "end_to_end", "p50_ms"))} sub="median end-to-end per incident"
        rows={[["End-to-end p95", ms(get(la, "end_to_end", "p95_ms"))], ["End-to-end max", ms(get(la, "end_to_end", "max_ms"))],
          ["LLM call p50", ms(get(la, "llm_call", "p50_ms"))], ["LLM call p95", ms(get(la, "llm_call", "p95_ms"))], ["LLM calls", num(get(la, "llm_call", "n"))]]}
        note={get(la, "note") as string} />
      <SuiteCard name="retrieval" s={re} headline={pct(get(re, "recall_at_3"), 0)} sub={`of ${num(get(re, "questions"))} questions find the expected document in the top 3`}
        rows={[["Recall@1", pct(get(re, "recall_at_1"), 0)], ["MRR", typeof get(re, "mrr") === "number" ? (get(re, "mrr") as number).toFixed(2) : "—"],
          ["Anomaly → playbook @1", pct(get(re, "anomaly_playbook_recall_at_1"), 0)], ["Anomaly → playbook @3", pct(get(re, "anomaly_playbook_recall_at_3"), 0)],
          ["Embedding model", String(get(re, "embedding_model") ?? "—")]]} note={get(re, "note") as string} />
    </div>
  );
}

function Cases({ results }: { results: EvalResultOut[] }) {
  const [only, setOnly] = useState(false);
  const shown = results.filter((r) => !only || r.passed === false);
  const fmtDetails = (d: Obj) => Object.entries(d).filter(([, v]) => typeof v !== "object" || v === null).slice(0, 6)
    .map(([k, v]) => `${k}: ${typeof v === "number" ? (Number.isInteger(v) ? v : v.toFixed(3)) : String(v)}`).join(" · ");
  return (
    <Card>
      <CardHeader title="Case-level results" subtitle={`${results.length} results · ${results.filter((r) => r.passed === false).length} failed`}
        action={<label className="flex items-center gap-2 text-xs text-slate-600"><input type="checkbox" checked={only} onChange={(e) => setOnly(e.target.checked)} className="rounded border-slate-300" />Failed only</label>} />
      <div className="max-h-96 overflow-y-auto">
        <table className="min-w-full text-xs" data-testid="case-table">
          <thead className="sticky top-0 bg-slate-50 text-left text-slate-500">
            <tr><th className="px-4 py-2 font-medium">Metric</th><th className="px-4 py-2 font-medium">Result</th><th className="px-4 py-2 text-right font-medium">Score</th><th className="px-4 py-2 font-medium">Details</th></tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {shown.map((r) => (
              <tr key={r.id}>
                <td className="whitespace-nowrap px-4 py-1.5 font-mono text-[11px] text-slate-600">{r.metric}</td>
                <td className="px-4 py-1.5">{r.passed == null ? <span className="text-slate-400">—</span> : r.passed ? <Badge tone="success">pass</Badge> : <Badge tone="danger">fail</Badge>}</td>
                <td className="tabular px-4 py-1.5 text-right">{r.latency_ms != null && r.metric.startsWith("latency") ? ms(r.latency_ms) : r.score == null ? "—" : r.score.toFixed(3)}</td>
                <td className="px-4 py-1.5 text-slate-500">{fmtDetails(r.details)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

export default function EvaluationPage() {
  const { datasets, dataset } = useDatasetContext();
  const runs = useEvalRuns();
  const start = useStartEval();
  const del = useDeleteEval();
  const synthetic = datasets.find((d) => d.is_synthetic) ?? dataset;
  const [dsId, setDsId] = useState<number | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  useEffect(() => { if (dsId == null && synthetic) setDsId(synthetic.id); }, [synthetic, dsId]);
  const list = runs.data ?? [];
  const current = list.find((r) => r.id === selected) ?? list[0];
  const detail = useEvalRun(current?.id ?? null, current?.status);
  const anyRunning = list.some((r) => r.status === "running");

  return (
    <>
      <PageHeader title="AI Evaluation"
        description="Measure numeric accuracy, factual consistency, recommendation validity, latency, anomaly detection and retrieval on the real pipelines. Only results from actual runs are shown."
        actions={
          <div className="flex max-w-full flex-wrap items-center gap-2">
            {datasets.length > 0 && (
              <Select aria-label="Evaluation dataset" value={dsId ?? ""} onChange={(e) => setDsId(Number(e.target.value))} className="max-w-[16rem]">
                {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
              </Select>
            )}
            <Button variant="primary" disabled={!dsId || start.isPending || anyRunning} onClick={() => dsId && start.mutate(dsId, { onSuccess: (r) => setSelected(r.id) })}>
              {anyRunning || start.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Play className="h-4 w-4" />}{anyRunning ? "Running…" : "Run evaluation"}
            </Button>
          </div>
        } />
      {start.error && <div className="mb-4"><ErrorState message={start.error.message} /></div>}
      {runs.error ? <ErrorState message={runs.error.message} />
        : !runs.data ? null
        : list.length === 0 ? (
          <Card><EmptyState icon={FlaskConical} title="No evaluation runs yet"
            description="Nothing is shown until an evaluation has actually been run. A run calls the configured model on every detected incident and scores the results; with the synthetic demo dataset it also scores anomaly detection against the injected ground truth." /></Card>
        ) : current && (
          <div className="space-y-5">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium text-slate-900">{current.name}</span>
              <Badge tone={current.status === "done" ? "success" : current.status === "failed" ? "danger" : "neutral"}>{current.status}</Badge>
              {current.summary?.is_mock ? <Badge tone="warning">Mock LLM</Badge> : <Badge tone="brand">{current.provider} · {current.model}</Badge>}
              <span className="text-xs text-slate-500">
                {current.config?.insight} · {current.config?.report} · embeddings {current.config?.embedding}
                {current.summary?.dataset && <> · {current.summary.dataset.name}</>}
                {current.summary?.seconds != null && <> · {current.summary.seconds}s</>}
              </span>
            </div>
            {current.summary?.is_mock && (
              <div role="note" className="flex gap-2 rounded-lg bg-amber-50 px-4 py-3 text-sm text-amber-900 ring-1 ring-inset ring-amber-200" data-testid="mock-caveat">
                <TriangleAlert className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{current.summary.caveat} Detection and retrieval scores do not depend on the LLM. To evaluate a real model, set <code className="rounded bg-amber-100 px-1">LLM_PROVIDER</code> and a key in <code className="rounded bg-amber-100 px-1">.env</code> and run again.</span>
              </div>
            )}
            {current.status === "running" && <p className="flex items-center gap-2 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Running… results appear when the run finishes.</p>}
            {current.status === "failed" && <ErrorState message={current.summary?.error ?? "The run failed."} />}
            {current.status === "done" && <Scorecards run={current} />}
            {current.status === "done" && detail.data && <Cases results={detail.data.results} />}

            <Card>
              <CardHeader title="Run history" subtitle="Compare runs across models, prompt versions and embeddings" />
              <div className="overflow-x-auto">
                <table className="min-w-full text-xs" data-testid="run-history">
                  <thead className="text-left text-slate-500">
                    <tr className="border-b border-slate-100">
                      {["Run", "Model", "Prompts", "Numeric acc.", "Citation valid.", "Rec. rules", "Detection recall", "Retrieval R@3", "E2E p50", ""].map((h) => <th key={h} className="whitespace-nowrap px-4 py-2 font-medium">{h}</th>)}
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {list.map((r) => {
                      const S = r.summary?.suites ?? {};
                      return (
                        <tr key={r.id} onClick={() => setSelected(r.id)} className={cn("cursor-pointer hover:bg-slate-50", current.id === r.id && "bg-brand-50/50")}>
                          <td className="whitespace-nowrap px-4 py-2"><div className="font-medium text-slate-800">{r.name}</div><div className="text-slate-400">{new Date(r.started_at).toLocaleString()} · {r.status}</div></td>
                          <td className="whitespace-nowrap px-4 py-2">{r.summary?.is_mock ? <Badge tone="warning">Mock</Badge> : r.model}</td>
                          <td className="whitespace-nowrap px-4 py-2 text-slate-500">{r.config?.insight}</td>
                          <td className="tabular px-4 py-2">{pct(get(S.numeric_accuracy, "numeric_accuracy"))}</td>
                          <td className="tabular px-4 py-2">{pct(get(S.factual_consistency, "citation_validity"))}</td>
                          <td className="tabular px-4 py-2">{pct(get(S.recommendation_validity, "rule_pass_rate"))}</td>
                          <td className="tabular px-4 py-2">{pct(get(S.anomaly_detection, "recall"), 0)}</td>
                          <td className="tabular px-4 py-2">{pct(get(S.retrieval, "recall_at_3"), 0)}</td>
                          <td className="tabular px-4 py-2">{ms(get(S.latency, "end_to_end", "p50_ms"))}</td>
                          <td className="px-4 py-2 text-right">
                            <button aria-label={`Delete run ${r.id}`} disabled={r.status === "running"} onClick={(e) => { e.stopPropagation(); del.mutate(r.id); }}
                              className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:opacity-30"><Trash2 className="h-3.5 w-3.5" /></button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </Card>
          </div>
        )}
    </>
  );
}
