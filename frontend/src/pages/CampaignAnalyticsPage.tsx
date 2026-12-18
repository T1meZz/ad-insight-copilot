import { FilterX, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { useAnomalies, useBreakdown, useFilters } from "../api/hooks";
import { DatasetBar } from "../components/data/DatasetBar";
import { RequireDataset } from "../components/data/NoDataset";
import { SyntheticBanner } from "../components/data/SyntheticBanner";
import { CampaignTable } from "../components/metrics/CampaignTable";
import { Button } from "../components/ui/Button";
import { Card, CardHeader } from "../components/ui/Card";
import { ErrorState } from "../components/ui/ErrorState";
import { PageHeader } from "../components/ui/PageHeader";
import { Select } from "../components/ui/Select";
import { Skeleton } from "../components/ui/Skeleton";
import { useDatasetContext, type DimensionFilters } from "../context/DatasetContext";
import { HEALTH_RULE, healthFromAnomalies } from "../lib/health";

const FILTER_DIMS: { key: keyof DimensionFilters; label: string }[] = [
  { key: "channel", label: "Channel" },
  { key: "objective", label: "Objective" },
  { key: "region", label: "Region" },
  { key: "device", label: "Device" },
];

export default function CampaignAnalyticsPage() {
  return (
    <>
      <PageHeader title="Campaign Analytics" description="Compare campaigns, sort by any metric and drill into ad groups and dimensions." />
      <RequireDataset><CampaignContent /></RequireDataset>
    </>
  );
}

function CampaignContent() {
  const { dataset, scope, range, filters, setFilter, clearFilters } = useDatasetContext();
  const anomalies = useAnomalies(dataset?.id ?? null);
  const options = useFilters(dataset?.id ?? null);
  const breakdown = useBreakdown(scope, "campaign_id");
  const [query, setQuery] = useState("");
  const [healthFilter, setHealthFilter] = useState("");

  const rows = useMemo(() => (breakdown.data?.rows ?? []).filter((r) => {
    const q = query.trim().toLowerCase();
    if (q && !`${r.label} ${r.key}`.toLowerCase().includes(q)) return false;
    if (healthFilter && range && healthFromAnomalies(anomalies.data?.anomalies, r.key, range).health !== healthFilter) return false;
    return true;
  }), [breakdown.data, query, healthFilter, anomalies.data, range]);

  if (!dataset || !scope || !range) return null;
  const active = Object.values(filters).some(Boolean) || query || healthFilter;

  return (
    <>
      <SyntheticBanner dataset={dataset} />
      <DatasetBar />
      <div className="mb-4 flex flex-wrap items-center gap-2" role="group" aria-label="Filters">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-4 w-4 text-slate-400" />
          <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search campaigns" aria-label="Search campaigns"
            className="w-56 rounded-lg border-0 py-1.5 pl-8 text-sm shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-500" />
        </div>
        {FILTER_DIMS.map(({ key, label }) => {
          const vals = (options.data?.[key] as string[] | undefined) ?? [];
          if (vals.length === 0) return null;
          return (
            <Select key={key} aria-label={label} value={filters[key] ?? ""} onChange={(e) => setFilter(key, e.target.value)}>
              <option value="">All {label.toLowerCase()}s</option>
              {vals.map((v) => <option key={v} value={v}>{v}</option>)}
            </Select>
          );
        })}
        <Select aria-label="Health" value={healthFilter} onChange={(e) => setHealthFilter(e.target.value)} title={HEALTH_RULE}>
          <option value="">Any health</option>
          <option value="at_risk">At risk</option>
          <option value="watch">Watch</option>
          <option value="healthy">Healthy</option>
        </Select>
        {active && <Button variant="ghost" size="sm" onClick={() => { clearFilters(); setQuery(""); setHealthFilter(""); }}><FilterX className="h-3.5 w-3.5" />Clear</Button>}
      </div>

      <Card>
        <CardHeader title="Campaigns" subtitle={`${rows.length} of ${breakdown.data?.rows.length ?? "…"} campaigns · change vs previous period under each value · click a column to sort`} />
        {breakdown.error ? <div className="p-5"><ErrorState message={breakdown.error.message} onRetry={() => breakdown.refetch()} /></div>
          : !breakdown.data ? <div className="p-5"><Skeleton className="h-64" /></div>
          : rows.length === 0 ? <p className="px-5 py-12 text-center text-sm text-slate-500">No campaigns match these filters.</p>
          : <CampaignTable rows={rows} anomalies={anomalies.data?.anomalies} range={range} linkTo={(r) => `/campaigns/${encodeURIComponent(r.key)}`} />}
      </Card>
    </>
  );
}
