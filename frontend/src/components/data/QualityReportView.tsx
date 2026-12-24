import { CircleAlert, CircleCheck, TriangleAlert } from "lucide-react";
import type { Issue, QualityReport } from "../../api/types";

function IssueList({ items, tone }: { items: Issue[]; tone: "error" | "warning" }) {
  const Icon = tone === "error" ? CircleAlert : TriangleAlert;
  const color = tone === "error" ? "text-rose-600" : "text-amber-600";
  return (
    <ul className="space-y-1.5">
      {items.map((i) => (
        <li key={i.code} className="flex gap-2 text-sm text-slate-700">
          <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${color}`} aria-label={tone} />
          <span>
            {i.message} <span className="text-slate-500">({i.count.toLocaleString()} row{i.count === 1 ? "" : "s"}
            {i.sample_rows.length > 0 && `, e.g. row ${i.sample_rows.join(", ")}`})</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

export function QualityReportView({ report }: { report: QualityReport }) {
  return (
    <div className="space-y-4">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {[
          ["Rows in file", report.rows_total],
          ["Loaded", report.rows_loaded],
          ["Dropped", report.rows_dropped],
          ["Campaigns", report.campaign_count],
        ].map(([k, v]) => (
          <div key={k} className="rounded-lg bg-slate-50 px-3 py-2">
            <dt className="text-xs text-slate-500">{k}</dt>
            <dd className="tabular text-lg font-semibold text-slate-900">{Number(v).toLocaleString()}</dd>
          </div>
        ))}
      </dl>
      <p className="text-sm text-slate-600">Date range: {report.date_min} → {report.date_max}</p>
      {report.errors.length === 0 && report.warnings.length === 0 && (
        <p className="flex items-center gap-2 text-sm text-emerald-700"><CircleCheck className="h-4 w-4" />No data quality issues found.</p>
      )}
      {report.errors.length > 0 && (
        <div><h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Dropped rows</h4><IssueList items={report.errors} tone="error" /></div>
      )}
      {report.warnings.length > 0 && (
        <div><h4 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500">Warnings (rows kept)</h4><IssueList items={report.warnings} tone="warning" /></div>
      )}
    </div>
  );
}
