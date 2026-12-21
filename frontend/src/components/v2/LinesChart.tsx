import { useState } from "react";
import { CartesianGrid, Line, LineChart, ReferenceArea, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { t } from "../../i18n/core";
import { CHART } from "../../lib/chartTheme";

export interface Series { key: string; name: string; color: string; dash?: string }

/** Small line chart with legend, tooltip and a table alternative. */
export function LinesChart({ data, x, series, fmt, fmtX = String, bands = [], zero, height = 240, label }: {
  data: Record<string, number | string | null>[]; x: string; series: Series[]; fmt: (v: number | null) => string; fmtX?: (v: string | number) => string;
  bands?: { from: string; to: string; label: string }[]; zero?: boolean; height?: number; label: string;
}) {
  const localX = (v: string | number) => t(fmtX(v));
  const [table, setTable] = useState(false);
  return (
    <figure aria-label={label}>
      <div className="mb-1 flex flex-wrap items-center gap-4 px-2 text-[11px] text-slate-600">
        {series.length > 1 && series.map((s) => <span key={s.key} className="flex items-center gap-1.5"><svg width="16" height="4" aria-hidden><line x1="0" x2="16" y1="2" y2="2" stroke={s.color} strokeWidth="2" strokeDasharray={s.dash} /></svg>{s.name}</span>)}
        <button className="ml-auto rounded px-2 py-1 font-medium hover:bg-slate-100" aria-pressed={table} onClick={() => setTable(!table)}>{table ? "View as chart" : "View as table"}</button>
      </div>
      {table ? (
        <div className="max-h-60 overflow-auto"><table className="w-full text-xs"><thead><tr className="text-left text-slate-500"><th className="px-2 py-1 font-medium">{x.charAt(0).toUpperCase() + x.slice(1)}</th>{series.map((s) => <th key={s.key} className="px-2 py-1 text-right font-medium">{s.name}</th>)}</tr></thead>
          <tbody>{data.map((r, i) => <tr key={i} className="border-t border-slate-100"><td className="px-2 py-1">{localX(r[x] as string)}</td>{series.map((s) => <td key={s.key} className="tabular px-2 py-1 text-right">{fmt(r[s.key] as number | null)}</td>)}</tr>)}</tbody></table></div>
      ) : (
        <div style={{ height }}>
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={data} margin={{ top: 14, right: 16, bottom: 0, left: 4 }}>
              <CartesianGrid stroke={CHART.grid} vertical={false} />
              <XAxis dataKey={x} tickFormatter={localX} tick={{ fontSize: 11, fill: CHART.axisText }} tickLine={false} axisLine={{ stroke: CHART.grid }} minTickGap={28} />
              <YAxis tickFormatter={(v) => fmt(v)} tick={{ fontSize: 11, fill: CHART.axisText }} tickLine={false} axisLine={false} width={64} domain={["auto", "auto"]} />
              {bands.map((b) => <ReferenceArea key={b.label} x1={b.from} x2={b.to} fill="#f1f5f9" fillOpacity={0.8} label={{ value: t(b.label), position: "insideTopLeft", fontSize: 10, fill: CHART.axisText }} />)}
              {zero && <ReferenceLine y={0} stroke={CHART.axisText} />}
              <Tooltip formatter={(v: number, n: string) => [fmt(v), n]} labelFormatter={localX} contentStyle={{ fontSize: 12, borderRadius: 8, borderColor: "#e2e8f0" }} />
              {series.map((s) => <Line key={s.key} type="linear" dataKey={s.key} name={t(s.name)} stroke={s.color} strokeWidth={2} strokeDasharray={s.dash} dot={data.length < 12 ? { r: 4, fill: s.color, strokeWidth: 0 } : false} activeDot={{ r: 4 }} isAnimationActive={false} connectNulls />)}
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </figure>
  );
}
