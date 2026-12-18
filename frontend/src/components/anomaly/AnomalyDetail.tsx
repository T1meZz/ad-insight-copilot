import { Link } from "react-router-dom";
import type { Anomaly, DimensionAttribution, MetricKey } from "../../api/types";
import { CHART } from "../../lib/chartTheme";
import { addDays, fmtDate, formatChange } from "../../lib/format";
import { fmtAnomalyValue, fmtImpact, headline, IMPACT_EXPLAIN, IMPACT_LABEL, isMetricKey, TYPE_LABEL } from "../../lib/anomaly";
import { METRIC_META, TREND_METRICS } from "../../lib/metrics";
import { TrendChart } from "../charts/TrendChart";
import { InsightPanel } from "../insight/InsightPanel";
import { Card, CardHeader } from "../ui/Card";
import { SeverityBadge } from "./SeverityBadge";

const DIM_LABEL: Record<string, string> = { device: "Device", ad_group: "Ad group", region: "Region", channel: "Channel" };

function chartMetric(a: Anomaly): MetricKey {
  if (a.anomaly_type === "zero_conversion") return "conversions";
  return isMetricKey(a.metric) ? a.metric : "spend";
}

function evidence(a: Anomaly): string {
  if (a.p_value != null) return a.p_value < 1e-6 ? `p < 1e-6` : `p = ${a.p_value.toPrecision(2)}`;
  if (a.robust_z != null) return `robust z = ${a.robust_z.toFixed(1)}`;
  return "—";
}

function Attribution({ dim, attr, a }: { dim: string; attr: DimensionAttribution; a: Anomaly }) {
  const top = attr.segments[0];
  const ratioMetric: MetricKey = a.anomaly_type === "zero_conversion" ? "cvr" : (a.metric as MetricKey);
  const pct = (v: number | null) => (v == null ? "—" : `${Math.round(v * 100)}%`);
  return (
    <div className="mb-4 last:mb-0">
      <div className="mb-1.5">
        <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-500">{DIM_LABEL[dim] ?? dim}</h4>
        <p className="mt-0.5 text-xs text-slate-600" data-testid={`attribution-${dim}`}>
          {attr.concentrated
            ? <>Concentrated in <strong>{attr.top_segment}</strong>: explains {pct(top.contribution_share)} of the change with {pct(top.share_of_denominator)} of the traffic.</>
            : <>Not concentrated: no single {(DIM_LABEL[dim] ?? dim).toLowerCase()} explains 70% or more of the change. Largest: {attr.top_segment} ({pct(top.contribution_share)} of the change, {pct(top.share_of_denominator)} of traffic).</>}
        </p>
      </div>
      <div className="overflow-x-auto"><table className="min-w-full text-xs">
        <thead className="text-left text-slate-400">
          <tr><th className="py-1 font-medium">Segment</th><th className="py-1 text-right font-medium">Traffic share</th>
            <th className="py-1 text-right font-medium">Baseline</th><th className="py-1 text-right font-medium">Window</th>
            <th className="py-1 text-right font-medium">Change</th><th className="w-40 py-1 pl-4 font-medium">Share of total change</th></tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {attr.segments.map((s) => {
            const share = s.contribution_share ?? 0;
            return (
              <tr key={s.segment}>
                <td className="py-1.5 font-medium text-slate-800">{s.segment}</td>
                <td className="tabular py-1.5 text-right text-slate-600">{pct(s.share_of_denominator)}</td>
                <td className="tabular py-1.5 text-right text-slate-600">{fmtRatio(ratioMetric, s.baseline_value)}</td>
                <td className="tabular py-1.5 text-right text-slate-900">{fmtRatio(ratioMetric, s.current_value)}</td>
                <td className="tabular py-1.5 text-right text-slate-600">{formatChange(s.change_pct)}</td>
                <td className="py-1.5 pl-4">
                  <div className="flex items-center gap-2">
                    <div className="h-1.5 flex-1 rounded-full bg-slate-100">
                      <div className="h-1.5 rounded-full" style={{ width: `${Math.min(Math.max(share, 0), 1) * 100}%`, background: CHART.series1 }} />
                    </div>
                    <span className="tabular w-10 text-right text-slate-600">{share > 1 ? ">100%" : pct(share)}</span>
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table></div>
    </div>
  );
}

function fmtRatio(m: MetricKey, v: number | null) {
  if (v == null) return "—";
  const meta = METRIC_META[m];
  if (meta.unit === "ratio") return `${(v * 100).toFixed(2)}%`;
  if (meta.unit === "multiple") return `${v.toFixed(2)}x`;
  return `$${v.toFixed(2)}`;
}

export function AnomalyDetail({ a, related, onSelect, dataMin, dataMax }: {
  a: Anomaly; related: Anomaly[]; onSelect: (id: number) => void; dataMin: string; dataMax: string;
}) {
  const m = chartMetric(a);
  const start = a.baseline_start < dataMin ? dataMin : a.baseline_start;
  const endPlus = addDays(a.window_end, 7);
  const scope = { dataset_id: a.dataset_id, start, end: endPlus > dataMax ? dataMax : endPlus, campaign_id: [a.campaign_id] };
  const metrics = [m, ...TREND_METRICS.filter((x) => x !== m)];
  const dims = Object.entries(a.contributions);

  return (
    <div className="space-y-5" data-testid="anomaly-detail">
      <Card>
        <div className="px-5 py-4">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={a.severity} />
            <span className="text-xs font-medium uppercase tracking-wide text-slate-400">{TYPE_LABEL[a.anomaly_type]}</span>
            <span className="ml-auto text-[11px] text-slate-400" title="Fact ID used when AI cites this anomaly">{a.fact_id}</span>
          </div>
          <h2 className="mt-2 text-lg font-semibold tracking-tight text-slate-900">{headline(a)}</h2>
          <p className="mt-0.5 text-sm text-slate-500">
            <Link to={`/campaigns/${encodeURIComponent(a.campaign_id)}`} className="font-medium text-slate-700 hover:text-brand-700 hover:underline">{a.campaign_name}</Link>
            {" · "}{fmtDate(a.window_start)} – {fmtDate(a.window_end, true)} ({a.days} day{a.days > 1 ? "s" : ""})
          </p>
          <dl className="mt-4 grid grid-cols-2 gap-3 xl:grid-cols-4">
            <Stat label={`Baseline · ${fmtDate(a.baseline_start)}–${fmtDate(a.baseline_end)}`} value={fmtAnomalyValue(a, a.baseline_value)} />
            <Stat label="During anomaly" value={fmtAnomalyValue(a, a.current_value)} />
            <Stat label="Change" value={formatChange(a.change_pct)} />
            <Stat label="Statistical evidence" value={evidence(a)} />
          </dl>
          {Object.keys(a.est_impact).length > 0 && (
            <dl className="mt-3 flex flex-wrap gap-x-6 gap-y-1 border-t border-slate-100 pt-3 text-sm">
              {Object.entries(a.est_impact).map(([k, v]) => (
                <div key={k} className="flex items-baseline gap-1.5" title={IMPACT_EXPLAIN[k]}>
                  <dt className="text-xs text-slate-500">{IMPACT_LABEL[k] ?? k}</dt>
                  <dd className="tabular font-medium text-slate-900">{fmtImpact(k, v)}</dd>
                </div>
              ))}
            </dl>
          )}
          {related.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-1.5 border-t border-slate-100 pt-3">
              <span className="text-xs text-slate-500">Same incident:</span>
              {related.map((r) => (
                <button key={r.id} onClick={() => onSelect(r.id)}
                  className="rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700 hover:bg-slate-200">
                  {r.metric_label} {formatChange(r.change_pct)}
                </button>
              ))}
            </div>
          )}
        </div>
      </Card>

      <TrendChart
        key={a.id} scope={scope} title="Campaign trend around the anomaly" metrics={metrics} initialMetric={m}
        dataMin={dataMin} compare={false}
        bands={[{ start: a.window_start, end: a.window_end, label: a.metric_label, emphasis: true }]}
      />

      {dims.length > 0 && (
        <Card>
          <CardHeader title="Where the change comes from" subtitle="Counterfactual: how much of the change disappears if one segment returns to its baseline rate" />
          <div className="px-5 py-4">{dims.map(([dim, attr]) => <Attribution key={dim} dim={dim} attr={attr} a={a} />)}</div>
        </Card>
      )}

      <InsightPanel anomalyId={a.id} />

      <Card>
        <details className="px-5 py-3 text-xs text-slate-600">
          <summary className="cursor-pointer select-none font-medium text-slate-700">How this was detected</summary>
          <p className="mt-2">{a.method}.</p>
          <p className="mt-1 text-slate-500">All values on this page are computed deterministically in Python from the dataset; no AI was involved.</p>
        </details>
      </Card>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-slate-50 px-3 py-2">
      <dt className="text-[11px] leading-tight text-slate-500">{label}</dt>
      <dd className="tabular mt-0.5 text-base font-semibold text-slate-900">{value}</dd>
    </div>
  );
}
