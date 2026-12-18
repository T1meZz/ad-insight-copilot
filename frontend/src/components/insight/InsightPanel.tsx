import { CircleCheck, Loader2, RefreshCw, ShieldAlert, Sparkles } from "lucide-react";
import { useMemo } from "react";
import { useGenerateInsight, useInsight, useReviewItem } from "../../api/hooks";
import type { AIItemOut, FactOut, InsightBundle, KbSource } from "../../api/types";
import { formatMetric } from "../../lib/format";
import { Markdown } from "../kb/Markdown";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { ErrorState } from "../ui/ErrorState";
import { Select } from "../ui/Select";
import { Skeleton } from "../ui/Skeleton";
import { EvidenceRow } from "./Evidence";
import { ReviewControls, ValidationNote } from "./ReviewControls";

const CATEGORY: Record<string, string> = {
  creative_refresh: "Creative", landing_page: "Landing page", tracking: "Tracking", budget_pacing: "Budget",
  bidding: "Bidding", targeting: "Targeting", reporting: "Reporting", other: "Other",
};
const LEVEL = ["", "Low", "Medium", "High"];

function MetaLine({ b }: { b: InsightBundle }) {
  const m = b.meta;
  const v = b.insight.validation;
  return (
    <div className="flex flex-wrap items-center gap-2 text-[11px] text-slate-500">
      {m.is_mock ? <Badge tone="warning">Mock LLM — template output, not model-generated</Badge> : <Badge tone="brand">{m.served_by ?? m.model}</Badge>}
      <span>prompt {m.prompt}</span>
      <span>· {m.attempts.length} attempt{m.attempts.length > 1 ? "s" : ""}</span>
      <span>· {Math.round(m.latency_ms)} ms</span>
      {v?.passed
        ? <Badge tone="success"><CircleCheck className="h-3 w-3" />All numbers verified against facts</Badge>
        : <Badge tone="danger"><ShieldAlert className="h-3 w-3" />Validation issues</Badge>}
    </div>
  );
}

function Recommendation({ r, anomalyId, facts, kb, rank }: {
  r: AIItemOut; anomalyId: number; facts: Map<string, FactOut>; kb: Map<string, KbSource>; rank: number;
}) {
  const review = useReviewItem({ type: "insight", anomalyId });
  const rescore = (field: "confidence" | "effort", v: number) => review.mutate({ id: r.id, body: { action: "rescore", [field]: v } });
  const disabled = r.status === "superseded" || review.isPending;
  return (
    <li className="px-5 py-4" data-testid={`rec-${r.id}`}>
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <span className="flex h-5 w-5 items-center justify-center rounded-full bg-slate-900 text-[11px] font-semibold text-white">{rank}</span>
        {r.category && <Badge tone="neutral">{CATEGORY[r.category] ?? r.category}</Badge>}
        <span className="ml-auto text-xs text-slate-500" title="Priority = Impact × (Confidence ÷ 3) ÷ Effort. Impact is computed in Python from the anomaly's estimated excess spend.">
          Priority <span className="tabular font-semibold text-slate-900">{formatMetric("spend", r.priority_score, { compact: true })}</span>
        </span>
      </div>
      <Markdown>{r.text}</Markdown>
      <EvidenceRow ids={r.evidence} facts={facts} kb={kb} />
      <div className="mt-2 flex flex-wrap items-center gap-3 text-xs text-slate-600">
        <label className="flex items-center gap-1.5">Confidence
          <Select aria-label={`Confidence for recommendation ${rank}`} value={r.confidence ?? 2} disabled={disabled}
            onChange={(e) => rescore("confidence", Number(e.target.value))} className="py-0.5 text-xs">
            {[1, 2, 3].map((n) => <option key={n} value={n}>{LEVEL[n]}</option>)}
          </Select>
        </label>
        <label className="flex items-center gap-1.5">Effort
          <Select aria-label={`Effort for recommendation ${rank}`} value={r.effort ?? 2} disabled={disabled}
            onChange={(e) => rescore("effort", Number(e.target.value))} className="py-0.5 text-xs">
            {[1, 2, 3].map((n) => <option key={n} value={n}>{LEVEL[n]}</option>)}
          </Select>
        </label>
        <span className="text-slate-400">Impact {formatMetric("spend", r.impact, { compact: true })}</span>
      </div>
      <ValidationNote item={r} />
      <ReviewControls item={r} target={{ type: "insight", anomalyId }} />
    </li>
  );
}

export function InsightPanel({ anomalyId }: { anomalyId: number }) {
  const q = useInsight(anomalyId);
  const gen = useGenerateInsight(anomalyId);
  const b = q.data;
  const facts = useMemo(() => new Map((b?.facts ?? []).map((f) => [f.id, f])), [b]);
  const kb = useMemo(() => new Map((b?.kb_sources ?? []).map((k) => [k.id, k])), [b]);

  const button = (
    <Button variant={b ? "secondary" : "primary"} size="sm" disabled={gen.isPending} onClick={() => gen.mutate()}>
      {gen.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : b ? <RefreshCw className="h-3.5 w-3.5" /> : <Sparkles className="h-3.5 w-3.5" />}
      {b ? "Regenerate" : "Generate insight"}
    </Button>
  );

  return (
    <div className="space-y-5" data-testid="insight-panel">
      <Card>
        <div className="flex flex-wrap items-start gap-3 border-b border-slate-100 px-5 py-4">
          <Sparkles className="mt-0.5 h-5 w-5 text-brand-600" />
          <div className="min-w-0 flex-1">
            <h3 className="text-sm font-semibold text-slate-900">AI explanation</h3>
            <p className="text-xs text-slate-500">Uses only the computed facts below and knowledge-base sections. Every number is a placeholder filled from the facts and checked.</p>
          </div>
          {button}
        </div>
        {gen.error && <div className="px-5 pt-4"><ErrorState message={gen.error.message} /></div>}
        {q.isLoading ? <div className="p-5"><Skeleton className="h-32" /></div>
          : !b ? (
            <p className="px-5 py-6 text-sm text-slate-500">
              No explanation yet. Generating one takes the facts and retrieved knowledge-base sections and produces likely causes and prioritized recommendations as drafts for review.
            </p>
          ) : (
            <div className="px-5 py-4">
              <MetaLine b={b} />
              {b.meta.kb_error && <p className="mt-2 text-xs text-amber-700">Knowledge base unavailable for this run: {b.meta.kb_error}</p>}
              <div className="mt-3" data-testid="insight-text"><Markdown>{b.insight.text}</Markdown></div>
              <EvidenceRow ids={b.insight.evidence} facts={facts} kb={kb} />
              <ValidationNote item={b.insight} />
              <ReviewControls item={b.insight} target={{ type: "insight", anomalyId }} />
            </div>
          )}
      </Card>

      {b && (
        <Card>
          <div className="border-b border-slate-100 px-5 py-4">
            <h3 className="text-sm font-semibold text-slate-900">Recommendations</h3>
            <p className="text-xs text-slate-500" title={b.impact?.formula}>
              Ranked by priority = impact × (confidence ÷ 3) ÷ effort. Impact {formatMetric("spend", b.impact?.value, { compact: true })} = estimated {b.impact?.basis.replace(/_/g, " ")} (Python). Change confidence or effort to re-rank.
            </p>
          </div>
          <ol className="divide-y divide-slate-100" aria-label="Recommendations">
            {b.recommendations.map((r, i) => <Recommendation key={r.id} r={r} rank={i + 1} anomalyId={anomalyId} facts={facts} kb={kb} />)}
          </ol>
        </Card>
      )}

      {b && (
        <Card>
          <details className="px-5 py-3">
            <summary className="cursor-pointer select-none text-sm font-medium text-slate-700">Inputs sent to the model ({b.facts.length} facts, {b.kb_sources.length} knowledge-base sections)</summary>
            <div className="mt-3 grid gap-5 xl:grid-cols-2">
              <table className="text-xs" data-testid="facts-table">
                <thead className="text-left text-slate-400"><tr><th className="py-1 pr-2 font-medium">ID</th><th className="py-1 pr-2 font-medium">Fact</th><th className="py-1 text-right font-medium">Value</th></tr></thead>
                <tbody className="divide-y divide-slate-100">
                  {b.facts.map((f) => (
                    <tr key={f.id}><td className="py-1 pr-2 font-mono text-slate-400">{f.id}</td><td className="py-1 pr-2 text-slate-700">{f.label}</td><td className="tabular py-1 text-right text-slate-900">{f.display}</td></tr>
                  ))}
                </tbody>
              </table>
              <div>
                <p className="mb-2 text-[11px] text-slate-500">Retrieval query: <span className="font-mono">{b.meta.kb_query}</span></p>
                <ul className="space-y-2 text-xs">
                  {b.kb_sources.map((k) => (
                    <li key={k.id} className="rounded-md bg-slate-50 px-3 py-2">
                      <span className="font-mono text-slate-400">{k.id}</span> <span className="font-medium text-slate-800">{k.title}</span>
                      {k.section && <span className="text-slate-500"> · {k.section}</span>}
                      {k.is_fictional && <span className="text-amber-700"> (fictional)</span>}
                      <span className="float-right text-slate-400">sim {k.score.toFixed(2)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          </details>
        </Card>
      )}
    </div>
  );
}
