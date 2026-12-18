import { Info } from "lucide-react";
import { Line, LineChart, ResponsiveContainer, YAxis } from "recharts";
import type { MetricKey, OverviewMetric, TimeseriesPoint } from "../../api/types";
import { cn } from "../../lib/cn";
import { CHART } from "../../lib/chartTheme";
import { formatMetric } from "../../lib/format";
import { METRIC_META } from "../../lib/metrics";
import { Card } from "../ui/Card";
import { ChangeChip } from "./ChangeChip";

export function KpiCard({ metric, data, series, size = "lg" }: {
  metric: MetricKey; data: OverviewMetric | undefined; series?: TimeseriesPoint[]; size?: "lg" | "sm";
}) {
  const meta = METRIC_META[metric];
  return (
    <Card className={cn("flex flex-col", size === "lg" ? "p-4" : "px-4 py-3")}>
      <div className="flex items-center">
        <span className="flex items-center gap-1 text-xs font-medium text-slate-500" data-testid={`kpi-label-${metric}`}>
          {meta.label}
          <span title={`${meta.label} = ${meta.formula} (computed in Python)`} className="cursor-help text-slate-300 hover:text-slate-500">
            <Info className="h-3 w-3" aria-label={`${meta.label} formula: ${meta.formula}`} />
          </span>
        </span>
      </div>
      <div className={cn("tabular mt-1 font-semibold tracking-tight text-slate-900", size === "lg" ? "text-2xl" : "text-lg")} data-testid={`kpi-value-${metric}`}>
        {formatMetric(metric, data?.value, { compact: true })}
      </div>
      <div className="mt-0.5 flex flex-wrap items-center gap-x-1.5 text-[11px] text-slate-400">
        {data?.previous == null ? <span>No prior data to compare</span> : (
          <>
            <ChangeChip metric={metric} value={data.change_pct} />
            <span>vs {formatMetric(metric, data.previous, { compact: true })}</span>
          </>
        )}
      </div>
      {size === "lg" && series && series.length > 1 && (
        <div className="mt-2 h-8" aria-hidden>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={series} margin={{ top: 2, bottom: 2, left: 0, right: 0 }}>
              <YAxis hide domain={["auto", "auto"]} />
              <Line type="monotone" dataKey={metric} stroke={CHART.series1} strokeWidth={1.5} dot={false} isAnimationActive={false} connectNulls />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}
