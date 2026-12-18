import type { BreakdownRow, MetricKey } from "../../api/types";
import { CHART } from "../../lib/chartTheme";
import { formatMetric } from "../../lib/format";
import { METRIC_META } from "../../lib/metrics";
import { ChangeChip } from "./ChangeChip";

const COLS: MetricKey[] = ["spend", "ctr", "cpc", "cvr", "cpa", "roas"];

/** Dimension breakdown with an inline spend-share bar (single series, so no legend). */
export function BreakdownTable({ rows, dimensionLabel }: { rows: BreakdownRow[]; dimensionLabel: string }) {
  return (
    <table className="min-w-full text-sm" data-testid="breakdown-table">
      <thead className="border-b border-slate-200 text-xs text-slate-500">
        <tr>
          <th className="px-3 py-2 text-left font-medium">{dimensionLabel}</th>
          <th className="w-48 px-3 py-2 text-left font-medium">Share of spend</th>
          {COLS.map((k) => <th key={k} className="px-3 py-2 text-right font-medium">{METRIC_META[k].label}</th>)}
        </tr>
      </thead>
      <tbody className="divide-y divide-slate-100">
        {rows.map((r) => {
          const share = r.spend_share ?? 0;
          return (
            <tr key={r.key}>
              <td className="px-3 py-2.5 font-medium text-slate-900">{r.label}</td>
              <td className="px-3 py-2.5">
                <div className="flex items-center gap-2" title={`${(share * 100).toFixed(1)}% of spend`}>
                  <div className="h-2 flex-1 rounded-full bg-slate-100">
                    <div className="h-2 rounded-full" style={{ width: `${Math.max(share * 100, 0.5)}%`, background: CHART.series1 }} />
                  </div>
                  <span className="tabular w-11 text-right text-xs text-slate-600">{(share * 100).toFixed(1)}%</span>
                </div>
              </td>
              {COLS.map((k) => (
                <td key={k} className="tabular whitespace-nowrap px-3 py-2.5 text-right">
                  <div className="text-slate-900">{formatMetric(k, r[k], { compact: true })}</div>
                  <ChangeChip metric={k} value={r.change_pct?.[k]} className="text-[11px]" />
                </td>
              ))}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
