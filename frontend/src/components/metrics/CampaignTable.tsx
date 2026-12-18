import { ChevronDown, ChevronUp } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type { Anomaly, BreakdownRow, MetricKey } from "../../api/types";
import { cn } from "../../lib/cn";
import { formatMetric } from "../../lib/format";
import { healthFromAnomalies, type Health } from "../../lib/health";
import { METRIC_META } from "../../lib/metrics";
import { ChangeChip } from "./ChangeChip";
import { HealthBadge } from "./HealthBadge";

const COLS: MetricKey[] = ["spend", "impressions", "clicks", "ctr", "cpc", "conversions", "cvr", "cpa", "roas"];
const HEALTH_ORDER: Record<Health, number> = { at_risk: 0, watch: 1, unknown: 2, healthy: 3 };
type SortKey = MetricKey | "label" | "health";

export function CampaignTable({ rows, linkTo, anomalies, range }: {
  rows: BreakdownRow[]; linkTo?: (row: BreakdownRow) => string; anomalies?: Anomaly[]; range: { start: string; end: string };
}) {
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: "spend", dir: -1 });
  const enriched = useMemo(() => rows.map((r) => ({ ...r, ...healthFromAnomalies(anomalies, r.key, range) })), [rows, anomalies, range]);
  const sorted = useMemo(() => {
    const val = (r: (typeof enriched)[number]) =>
      sort.key === "label" ? r.label : sort.key === "health" ? HEALTH_ORDER[r.health] : r[sort.key];
    return [...enriched].sort((a, b) => {
      const va = val(a), vb = val(b);
      if (va == null) return 1;
      if (vb == null) return -1;
      return (va < vb ? -1 : va > vb ? 1 : 0) * sort.dir;
    });
  }, [enriched, sort]);

  const header = (key: SortKey, label: string, right = true, sticky = false) => (
    <th key={key} scope="col" className={cn("whitespace-nowrap px-3 py-2.5 font-medium", right ? "text-right" : "text-left", sticky && "sticky left-0 z-[1] bg-slate-50")}
      aria-sort={sort.key === key ? (sort.dir === 1 ? "ascending" : "descending") : "none"}>
      <button className={cn("inline-flex items-center gap-0.5 hover:text-slate-900", right && "flex-row-reverse")}
        onClick={() => setSort((s) => ({ key, dir: s.key === key ? (s.dir === 1 ? -1 : 1) : key === "label" || key === "health" ? 1 : -1 }))}>
        {label}
        {sort.key === key ? (sort.dir === 1 ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />) : <span className="w-3" />}
      </button>
    </th>
  );

  return (
    <div className="overflow-x-auto">
      <table className="min-w-full text-sm" data-testid="campaign-table">
        <thead className="border-b border-slate-200 bg-slate-50/60 text-xs text-slate-500">
          <tr>
            {header("label", "Campaign", false, true)}
            {header("health", "Health", false)}
            {COLS.map((k) => header(k, METRIC_META[k].label))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {sorted.map((r) => (
            <tr key={r.key} className="group hover:bg-slate-50">
              <td className="sticky left-0 z-[1] min-w-[16rem] max-w-[20rem] bg-white px-3 py-2.5 shadow-[1px_0_0_#e2e8f0] group-hover:bg-slate-50">
                {linkTo ? (
                  <Link to={linkTo(r)} className="font-medium text-slate-900 hover:text-brand-700 hover:underline">{r.label}</Link>
                ) : <span className="font-medium text-slate-900">{r.label}</span>}
                {r.label !== r.key && <div className="text-[11px] text-slate-400">{r.key}</div>}
              </td>
              <td className="px-3 py-2.5"><HealthBadge health={r.health} reasons={r.reasons} /></td>
              {COLS.map((k) => (
                <td key={k} className="tabular whitespace-nowrap px-3 py-2.5 text-right">
                  <div className="text-slate-900">{formatMetric(k, r[k], { compact: true })}</div>
                  <ChangeChip metric={k} value={r.change_pct?.[k]} className="text-[11px]" />
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
