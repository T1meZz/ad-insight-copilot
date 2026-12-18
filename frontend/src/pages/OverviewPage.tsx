import { ArrowRight } from "lucide-react";
import { Link } from "react-router-dom";
import { useAnomalies, useBreakdown, useOverview, useTimeseries } from "../api/hooks";
import { DatasetBar } from "../components/data/DatasetBar";
import { RequireDataset } from "../components/data/NoDataset";
import { SyntheticBanner } from "../components/data/SyntheticBanner";
import { TrendChart } from "../components/charts/TrendChart";
import { BreakdownTable } from "../components/metrics/BreakdownTable";
import { SeverityBadge } from "../components/anomaly/SeverityBadge";
import { KpiCard } from "../components/metrics/KpiCard";
import { Card, CardHeader } from "../components/ui/Card";
import { ErrorState } from "../components/ui/ErrorState";
import { PageHeader } from "../components/ui/PageHeader";
import { Skeleton } from "../components/ui/Skeleton";
import { useDatasetContext } from "../context/DatasetContext";
import { fmtDate } from "../lib/format";
import { headline, overlaps, primaryImpact } from "../lib/anomaly";
import { HEADLINE_METRICS, SECONDARY_METRICS } from "../lib/metrics";

export default function OverviewPage() {
  return (
    <>
      <PageHeader title="Overview Dashboard" description="Account-level KPIs, trends and campaigns that need attention." />
      <RequireDataset><OverviewContent /></RequireDataset>
    </>
  );
}

function OverviewContent() {
  const { dataset, scope, range } = useDatasetContext();
  const anomalies = useAnomalies(dataset?.id ?? null);
  const overview = useOverview(scope);
  const series = useTimeseries(scope);
  const channels = useBreakdown(scope, "channel");
  if (!dataset || !scope || !range) return null;

  const inRange = (anomalies.data?.anomalies ?? []).filter((a) => a.is_primary && overlaps(a, range));
  const top = inRange.slice(0, 5);

  return (
    <>
      <SyntheticBanner dataset={dataset} />
      <DatasetBar />
      {overview.error && <div className="mb-4"><ErrorState message={overview.error.message} onRetry={() => overview.refetch()} /></div>}

      <section aria-label="Key metrics" className="mb-4 grid grid-cols-2 gap-4 lg:grid-cols-5">
        {HEADLINE_METRICS.map((k) => overview.data
          ? <KpiCard key={k} metric={k} data={overview.data.metrics[k]} series={series.data?.points} />
          : <Skeleton key={k} className="h-32" />)}
      </section>
      <section aria-label="Delivery metrics" className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        {SECONDARY_METRICS.map((k) => overview.data
          ? <KpiCard key={k} metric={k} data={overview.data.metrics[k]} size="sm" />
          : <Skeleton key={k} className="h-20" />)}
      </section>

      <div className="mb-6 grid gap-6 xl:grid-cols-3">
        <div className="xl:col-span-2"><TrendChart scope={scope} dataMin={dataset.date_min} /></div>
        <Card>
          <CardHeader title="Top anomalies" subtitle={`Statistically detected, overlapping the selected period${inRange.length > 5 ? ` · showing 5 of ${inRange.length}` : ""}`} />
          <div className="divide-y divide-slate-100" data-testid="top-anomalies">
            {anomalies.error ? <div className="p-5"><ErrorState message={anomalies.error.message} /></div>
              : !anomalies.data ? <div className="p-5"><Skeleton className="h-40" /></div>
              : top.length === 0 ? <p className="px-5 py-8 text-center text-sm text-slate-500">No anomalies detected in this period.</p>
              : top.map((a) => {
                const imp = primaryImpact(a);
                return (
                  <Link key={a.id} to={`/insights?anomaly=${a.id}`} className="block px-5 py-3 hover:bg-slate-50">
                    <div className="flex items-center gap-2">
                      <SeverityBadge severity={a.severity} />
                      <span className="ml-auto text-[11px] text-slate-400">{fmtDate(a.window_start)} – {fmtDate(a.window_end)}</span>
                    </div>
                    <div className="mt-1 text-sm font-medium text-slate-900">{headline(a)}</div>
                    <div className="truncate text-xs text-slate-500">{a.campaign_name}{imp && ` · ${imp.label.toLowerCase()} ${imp.value}`}</div>
                  </Link>
                );
              })}
          </div>
          <div className="flex justify-end border-t border-slate-100 px-5 py-2.5">
            <Link to="/insights" className="inline-flex items-center gap-1 text-xs font-medium text-brand-600 hover:text-brand-700">All anomalies<ArrowRight className="h-3 w-3" /></Link>
          </div>
        </Card>
      </div>

      <Card>
        <CardHeader title="Performance by channel" subtitle="Generic placement types in this dataset" />
        <div className="overflow-x-auto px-2 py-1">
          {channels.data ? <BreakdownTable rows={channels.data.rows} dimensionLabel="Channel" /> : <Skeleton className="m-3 h-32" />}
        </div>
      </Card>
    </>
  );
}
