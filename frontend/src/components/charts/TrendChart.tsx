import { Table2, TrendingUp } from "lucide-react";
import { useMemo, useState } from "react";
import { Area, CartesianGrid, ComposedChart, Line, ReferenceArea, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useTimeseries } from "../../api/hooks";
import type { MetricKey, Scope } from "../../api/types";
import { cn } from "../../lib/cn";
import { t } from "../../i18n/core";
import { CHART } from "../../lib/chartTheme";
import { addDays, fmtDate, formatMetric } from "../../lib/format";
import { METRIC_META, TREND_METRICS } from "../../lib/metrics";
import { Card, CardHeader } from "../ui/Card";
import { ErrorState } from "../ui/ErrorState";
import { Skeleton } from "../ui/Skeleton";

interface Row { idx: number; date: string; prevDate: string | null; current: number | null; previous: number | null }

export function previousScope(scope: Scope): Scope {
  const days = Math.round((Date.parse(scope.end) - Date.parse(scope.start)) / 864e5) + 1;
  return { ...scope, start: addDays(scope.start, -days), end: addDays(scope.start, -1) };
}

export interface Band { start: string; end: string; label: string; emphasis?: boolean }

/** Largest x category <= d (categories sorted ascending); falls back to the first. */
function snap(dates: string[], d: string): string | undefined {
  let out: string | undefined;
  for (const x of dates) if (x <= d) out = x;
  return out ?? dates[0];
}

export function TrendChart({ scope, title = "Performance trend", metrics = TREND_METRICS, dataMin, bands = [], compare = true, initialMetric }: {
  scope: Scope; title?: string; metrics?: MetricKey[]; dataMin?: string; bands?: Band[]; compare?: boolean; initialMetric?: MetricKey;
}) {
  const [metric, setMetric] = useState<MetricKey>(initialMetric && metrics.includes(initialMetric) ? initialMetric : metrics[0]);
  const [granularity, setGranularity] = useState<"day" | "week">("day");
  const [asTable, setAsTable] = useState(false);
  const prevScope = useMemo(() => previousScope(scope), [scope]);
  const showPrev = compare && (!dataMin || prevScope.end >= dataMin);
  const cur = useTimeseries(scope, granularity);
  const prev = useTimeseries(showPrev ? prevScope : null, granularity);
  const meta = METRIC_META[metric];

  const rows: Row[] = useMemo(() => {
    const c = cur.data?.points ?? [];
    const p = prev.data?.points ?? [];
    // align the previous period by position from the period start
    const offset = granularity === "day" && showPrev ? 0 : Math.max(0, p.length - c.length);
    return c.map((pt, i) => {
      const pp = showPrev ? p[i + offset] : undefined;
      return { idx: i, date: pt.date, prevDate: pp?.date ?? null, current: pt[metric], previous: pp ? pp[metric] : null };
    });
  }, [cur.data, prev.data, metric, granularity, showPrev]);

  const partialPrev = showPrev && dataMin != null && prevScope.start < dataMin;
  const xs = rows.map((r) => r.date);
  const visibleBands = xs.length
    ? bands.filter((b) => b.end >= xs[0] && b.start <= scope.end).map((b) => ({ ...b, x1: snap(xs, b.start < xs[0] ? xs[0] : b.start), x2: snap(xs, b.end) }))
    : [];

  return (
    <Card>
      <CardHeader
        title={title}
        subtitle={`${meta.label} · ${granularity === "day" ? "daily" : "weekly"} · ${meta.formula}`}
        action={
          <div className="flex items-center gap-2">
            <div role="group" aria-label="Granularity" className="inline-flex rounded-md bg-slate-100 p-0.5">
              {(["day", "week"] as const).map((g) => (
                <button key={g} aria-pressed={granularity === g} onClick={() => setGranularity(g)}
                  className={cn("rounded px-2 py-0.5 text-xs font-medium", granularity === g ? "bg-white text-slate-900 shadow-sm" : "text-slate-500")}>
                  {g === "day" ? "Daily" : "Weekly"}
                </button>
              ))}
            </div>
            <button onClick={() => setAsTable((v) => !v)} aria-pressed={asTable}
              className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100">
              {asTable ? <TrendingUp className="h-3.5 w-3.5" /> : <Table2 className="h-3.5 w-3.5" />}{asTable ? "View as chart" : "View as table"}
            </button>
          </div>
        }
      />
      <div className="flex flex-wrap items-center justify-between gap-2 px-5 pt-3">
        <div role="tablist" aria-label="Metric" className="flex flex-wrap gap-1">
          {metrics.map((k) => (
            <button key={k} role="tab" aria-selected={metric === k} onClick={() => setMetric(k)}
              className={cn("rounded-md px-2.5 py-1 text-xs font-medium",
                metric === k ? "bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-200" : "text-slate-500 hover:bg-slate-50 hover:text-slate-800")}>
              {METRIC_META[k].label}
            </button>
          ))}
        </div>
        {!asTable && (
          <ul aria-label="Legend" className="flex items-center gap-4 text-[11px] text-slate-600">
            <li className="flex items-center gap-1.5"><span className="h-0.5 w-4 rounded" style={{ background: CHART.series1 }} />{showPrev ? "Selected period" : meta.label}</li>
            {showPrev && <li className="flex items-center gap-1.5"><span className="h-0.5 w-4 rounded" style={{ background: CHART.comparison }} />Previous period</li>}
            {visibleBands.length > 0 && <li className="flex items-center gap-1.5"><span className="h-3 w-4 rounded-sm" style={{ background: CHART.anomalyFill, outline: `1px solid ${CHART.anomalyStroke}` }} />Anomaly window</li>}
          </ul>
        )}
      </div>
      <div className="px-3 pb-4 pt-2">
        {cur.error ? <div className="px-2"><ErrorState message={cur.error.message} onRetry={() => cur.refetch()} /></div>
          : !cur.data ? <Skeleton className="mx-2 h-72" />
          : asTable ? <TrendTable rows={rows} metric={metric} showPrev={showPrev} />
          : (
            <div className="h-72" data-testid="trend-chart">
              <ResponsiveContainer width="100%" height="100%">
                <ComposedChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 8 }}>
                  <CartesianGrid stroke={CHART.grid} vertical={false} />
                  <XAxis dataKey="date" tickFormatter={(d) => fmtDate(d)} tick={{ fontSize: 11, fill: CHART.axisText }}
                    tickLine={false} axisLine={{ stroke: CHART.grid }} minTickGap={24} />
                  <YAxis tickFormatter={(v) => formatMetric(metric, v, { compact: true })} tick={{ fontSize: 11, fill: CHART.axisText }}
                    tickLine={false} axisLine={false} width={64} domain={["auto", "auto"]} />
                  {visibleBands.map((b, i) => (
                    <ReferenceArea key={i} x1={b.x1} x2={b.x2} ifOverflow="visible" fill={CHART.anomalyFill}
                      fillOpacity={b.emphasis ? 1 : 0.5} stroke={b.emphasis ? CHART.anomalyStroke : "none"} strokeOpacity={0.6}
                      label={b.emphasis ? { value: t(b.label), position: "insideTopLeft", fontSize: 10, fill: CHART.axisText } : undefined} />
                  ))}
                  <Tooltip content={<TrendTooltip metric={metric} />} cursor={{ stroke: CHART.axisText, strokeWidth: 1 }} />
                  <Area type="monotone" dataKey="current" name={t("Selected period")} stroke="none" fill={CHART.series1} fillOpacity={0.1}
                    isAnimationActive={false} legendType="none" connectNulls />
                  {showPrev && (
                    <Line type="monotone" dataKey="previous" name={t("Previous period")} stroke={CHART.comparison} strokeWidth={2}
                      dot={false} activeDot={{ r: 4, stroke: CHART.surface, strokeWidth: 2 }} isAnimationActive={false} connectNulls />
                  )}
                  <Line type="monotone" dataKey="current" name={t("Selected period")} stroke={CHART.series1} strokeWidth={2}
                    dot={false} activeDot={{ r: 4, stroke: CHART.surface, strokeWidth: 2 }} isAnimationActive={false} connectNulls />
                </ComposedChart>
              </ResponsiveContainer>
            </div>
          )}
        {partialPrev && <p className="px-2 pt-1 text-[11px] text-slate-400">Previous period starts before the dataset; its early points are missing.</p>}
      </div>
    </Card>
  );
}

function TrendTooltip({ active, payload, metric }: { active?: boolean; payload?: { payload: Row }[]; metric: MetricKey }) {
  if (!active || !payload?.length) return null;
  const r = payload[0].payload;
  return (
    <div className="rounded-lg bg-white px-3 py-2 text-xs shadow-lg ring-1 ring-slate-200">
      <div className="mb-1 font-medium text-slate-900">{METRIC_META[metric].label}</div>
      <div className="flex items-center gap-2 text-slate-700">
        <span className="h-0.5 w-3 rounded" style={{ background: CHART.series1 }} />
        {fmtDate(r.date, true)}<span className="tabular ml-auto pl-4 font-medium text-slate-900">{formatMetric(metric, r.current)}</span>
      </div>
      {r.prevDate && (
        <div className="flex items-center gap-2 text-slate-500">
          <span className="h-0.5 w-3 rounded" style={{ background: CHART.comparison }} />
          {fmtDate(r.prevDate, true)}<span className="tabular ml-auto pl-4">{formatMetric(metric, r.previous)}</span>
        </div>
      )}
    </div>
  );
}

function TrendTable({ rows, metric, showPrev }: { rows: Row[]; metric: MetricKey; showPrev: boolean }) {
  return (
    <div className="mx-2 max-h-72 overflow-y-auto rounded-lg ring-1 ring-slate-200">
      <table className="min-w-full text-xs" data-testid="trend-table">
        <thead className="sticky top-0 bg-slate-50 text-left text-slate-500">
          <tr><th className="px-3 py-2 font-medium">Date</th><th className="px-3 py-2 text-right font-medium">{METRIC_META[metric].label}</th>
            {showPrev && <><th className="px-3 py-2 font-medium">Previous date</th><th className="px-3 py-2 text-right font-medium">Previous</th></>}</tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {rows.map((r) => (
            <tr key={r.date}>
              <td className="px-3 py-1.5">{r.date}</td><td className="tabular px-3 py-1.5 text-right">{formatMetric(metric, r.current)}</td>
              {showPrev && <><td className="px-3 py-1.5 text-slate-500">{r.prevDate ?? "—"}</td><td className="tabular px-3 py-1.5 text-right text-slate-500">{formatMetric(metric, r.previous)}</td></>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
