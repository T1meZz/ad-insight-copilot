import { Loader2, RefreshCw, SearchCheck } from "lucide-react";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useAnomalies, useRunDetection } from "../api/hooks";
import type { Severity } from "../api/types";
import { AnomalyDetail } from "../components/anomaly/AnomalyDetail";
import { AnomalyListItem } from "../components/anomaly/AnomalyListItem";
import { RequireDataset } from "../components/data/NoDataset";
import { SyntheticBanner } from "../components/data/SyntheticBanner";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { ErrorState } from "../components/ui/ErrorState";
import { PageHeader } from "../components/ui/PageHeader";
import { Select } from "../components/ui/Select";
import { Skeleton } from "../components/ui/Skeleton";
import { useDatasetContext } from "../context/DatasetContext";
import { cn } from "../lib/cn";

export default function InsightsPage() {
  return (
    <>
      <PageHeader title="AI Insights" description="Statistically detected anomalies, AI explanations grounded in computed facts, and prioritized recommendations for review." />
      <RequireDataset><InsightsContent /></RequireDataset>
    </>
  );
}

function InsightsContent() {
  const { dataset, datasets, setDatasetId } = useDatasetContext();
  const q = useAnomalies(dataset?.id ?? null);
  const rerun = useRunDetection();
  const [params, setParams] = useSearchParams();
  const [severity, setSeverity] = useState<Severity | "">("");
  const [allMetrics, setAllMetrics] = useState(false);

  const all = useMemo(() => q.data?.anomalies ?? [], [q.data]);
  const list = all.filter((a) => (allMetrics || a.is_primary) && (!severity || a.severity === severity));
  const selectedId = Number(params.get("anomaly")) || list[0]?.id;
  const selected = all.find((a) => a.id === selectedId) ?? list[0];
  const byId = new Map(all.map((a) => [a.id, a]));
  if (!dataset) return null;

  const select = (id: number) => setParams((p) => { p.set("anomaly", String(id)); return p; }, { replace: true });
  const counts = { high: 0, medium: 0, low: 0 } as Record<Severity, number>;
  all.filter((a) => a.is_primary).forEach((a) => counts[a.severity]++);

  return (
    <>
      <SyntheticBanner dataset={dataset} />
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <Select aria-label="Dataset" value={dataset.id} onChange={(e) => setDatasetId(Number(e.target.value))} className="max-w-xs">
          {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </Select>
        {q.data?.run && (
          <span className="text-xs text-slate-500" data-testid="run-summary">
            {q.data.run.incident_count} incident{q.data.run.incident_count === 1 ? "" : "s"} · {q.data.run.anomaly_count} metric anomalies ·
            {" "}{counts.high} high · {counts.medium} medium · {counts.low} low · detected in {Math.round(q.data.run.duration_ms ?? 0)} ms
          </span>
        )}
        <Button className="ml-auto" size="sm" disabled={rerun.isPending} onClick={() => rerun.mutate(dataset.id)}>
          {rerun.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}Re-run detection
        </Button>
      </div>

      {q.error ? <ErrorState message={q.error.message} onRetry={() => q.refetch()} />
        : !q.data ? <div className="grid gap-5 lg:grid-cols-[19rem_minmax(0,1fr)]"><Skeleton className="h-96" /><Skeleton className="h-96" /></div>
        : all.length === 0 ? (
          <Card><EmptyState icon={SearchCheck} title="No anomalies detected"
            description="No metric deteriorated beyond the detection thresholds in this dataset. Short datasets (under ~4 weeks) cannot be tested for sustained shifts." /></Card>
        ) : (
          <div className="grid items-start gap-5 lg:grid-cols-[19rem_minmax(0,1fr)]">
            <Card className="overflow-hidden lg:sticky lg:top-20">
              <div className="flex items-center gap-2 border-b border-slate-100 px-4 py-2.5">
                <Select aria-label="Severity" value={severity} onChange={(e) => setSeverity(e.target.value as Severity | "")} className="text-xs">
                  <option value="">All severities</option><option value="high">High</option><option value="medium">Medium</option><option value="low">Low</option>
                </Select>
                <div role="group" aria-label="Granularity of list" className="ml-auto inline-flex rounded-md bg-slate-100 p-0.5">
                  {[["Incidents", false], ["All metrics", true]].map(([label, v]) => (
                    <button key={String(label)} aria-pressed={allMetrics === v} onClick={() => setAllMetrics(v as boolean)}
                      className={cn("rounded px-2 py-0.5 text-xs font-medium", allMetrics === v ? "bg-white text-slate-900 shadow-sm" : "text-slate-500")}>{label as string}</button>
                  ))}
                </div>
              </div>
              <div className="max-h-[70vh] divide-y divide-slate-100 overflow-y-auto" role="list" aria-label="Anomalies">
                {list.length === 0 && <p className="px-4 py-8 text-center text-sm text-slate-500">No anomalies match this filter.</p>}
                {list.map((a) => (
                  <AnomalyListItem key={a.id} a={a} selected={selected?.id === a.id} onClick={() => select(a.id)}
                    relatedLabels={allMetrics ? undefined : a.related_ids.map((id) => byId.get(id)?.metric_label).filter(Boolean) as string[]} />
                ))}
              </div>
            </Card>
            {selected && (
              <AnomalyDetail a={selected} related={selected.related_ids.map((id) => byId.get(id)!).filter(Boolean)}
                onSelect={select} dataMin={dataset.date_min} dataMax={dataset.date_max} />
            )}
          </div>
        )}
    </>
  );
}
