import { ArrowLeft } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useAnomalies, useBreakdown, useFilters, useOverview } from "../api/hooks";
import type { Dimension, Scope } from "../api/types";
import { TrendChart } from "../components/charts/TrendChart";
import { DatasetBar } from "../components/data/DatasetBar";
import { RequireDataset } from "../components/data/NoDataset";
import { SyntheticBanner } from "../components/data/SyntheticBanner";
import { BreakdownTable } from "../components/metrics/BreakdownTable";
import { HealthBadge } from "../components/metrics/HealthBadge";
import { KpiCard } from "../components/metrics/KpiCard";
import { Card, CardHeader } from "../components/ui/Card";
import { ErrorState } from "../components/ui/ErrorState";
import { Skeleton } from "../components/ui/Skeleton";
import { useDatasetContext } from "../context/DatasetContext";
import { cn } from "../lib/cn";
import { healthFromAnomalies } from "../lib/health";
import { AnomalyListItem } from "../components/anomaly/AnomalyListItem";
import { useNavigate } from "react-router-dom";
import { HEADLINE_METRICS, SECONDARY_METRICS } from "../lib/metrics";

const DIMS: { key: Dimension; label: string }[] = [
  { key: "ad_group", label: "Ad group" },
  { key: "device", label: "Device" },
  { key: "region", label: "Region" },
];

export default function CampaignDetailPage() {
  return <RequireDataset><CampaignDetail /></RequireDataset>;
}

function CampaignDetail() {
  const { campaignId = "" } = useParams();
  const { dataset, scope: baseScope, range } = useDatasetContext();
  const anomalies = useAnomalies(dataset?.id ?? null);
  const navigate = useNavigate();
  const options = useFilters(dataset?.id ?? null);
  const [dim, setDim] = useState<Dimension>("ad_group");
  const scope = useMemo<Scope | null>(() => baseScope && { ...baseScope, campaign_id: [campaignId] }, [baseScope, campaignId]);
  const overview = useOverview(scope);
  const breakdown = useBreakdown(scope, dim);
  if (!dataset || !scope || !range) return null;

  const campaign = options.data?.campaigns.find((c) => c.id === campaignId);
  if (options.data && !campaign) {
    return <ErrorState message={`Campaign "${campaignId}" is not in this dataset.`} />;
  }
  const h = healthFromAnomalies(anomalies.data?.anomalies, campaignId, range);
  const mine = (anomalies.data?.anomalies ?? []).filter((a) => a.campaign_id === campaignId);
  const bands = mine.filter((a) => a.is_primary).map((a) => ({ start: a.window_start, end: a.window_end, label: a.metric_label, emphasis: true }));

  return (
    <>
      <Link to="/campaigns" className="mb-3 inline-flex items-center gap-1 text-sm text-slate-500 hover:text-slate-900"><ArrowLeft className="h-4 w-4" />All campaigns</Link>
      <div className="mb-6 flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold tracking-tight text-slate-900">{campaign?.name ?? campaignId}</h1>
        <span className="text-sm text-slate-400">{campaignId}</span>
        {anomalies.data && <HealthBadge health={h.health} reasons={h.reasons} />}
      </div>
      <SyntheticBanner dataset={dataset} />
      <DatasetBar />
      {overview.error && <div className="mb-4"><ErrorState message={overview.error.message} /></div>}
      <section aria-label="Campaign metrics" className="mb-4 grid grid-cols-2 gap-4 lg:grid-cols-5">
        {HEADLINE_METRICS.map((k) => overview.data ? <KpiCard key={k} metric={k} data={overview.data.metrics[k]} size="sm" /> : <Skeleton key={k} className="h-20" />)}
      </section>
      <section aria-label="Campaign delivery metrics" className="mb-6 grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
        {SECONDARY_METRICS.map((k) => overview.data ? <KpiCard key={k} metric={k} data={overview.data.metrics[k]} size="sm" /> : <Skeleton key={k} className="h-20" />)}
      </section>
      <div className="mb-6"><TrendChart scope={scope} title="Campaign trend" dataMin={dataset.date_min} bands={bands} /></div>
      {mine.length > 0 && (
        <Card className="mb-6">
          <CardHeader title="Detected anomalies" subtitle="All dates in this dataset · click for details" />
          <div className="divide-y divide-slate-100">
            {mine.filter((a) => a.is_primary).map((a) => (
              <AnomalyListItem key={a.id} a={a} onClick={() => navigate(`/insights?anomaly=${a.id}`)}
                relatedLabels={a.related_ids.map((id) => mine.find((x) => x.id === id)?.metric_label).filter(Boolean) as string[]} />
            ))}
          </div>
        </Card>
      )}
      <Card>
        <CardHeader
          title="Breakdown"
          subtitle="Where the change comes from"
          action={
            <div role="tablist" aria-label="Breakdown dimension" className="inline-flex rounded-md bg-slate-100 p-0.5">
              {DIMS.map((d) => (
                <button key={d.key} role="tab" aria-selected={dim === d.key} onClick={() => setDim(d.key)}
                  className={cn("rounded px-2.5 py-1 text-xs font-medium", dim === d.key ? "bg-white text-slate-900 shadow-sm" : "text-slate-500")}>
                  {d.label}
                </button>
              ))}
            </div>
          }
        />
        <div className="overflow-x-auto px-2 py-1">
          {breakdown.data ? <BreakdownTable rows={breakdown.data.rows} dimensionLabel={DIMS.find((d) => d.key === dim)!.label} /> : <Skeleton className="m-3 h-32" />}
        </div>
      </Card>
    </>
  );
}
