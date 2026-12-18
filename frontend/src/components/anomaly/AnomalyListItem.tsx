import type { Anomaly } from "../../api/types";
import { cn } from "../../lib/cn";
import { headline, primaryImpact, TYPE_LABEL } from "../../lib/anomaly";
import { fmtDate } from "../../lib/format";
import { SeverityBadge } from "./SeverityBadge";

export function AnomalyListItem({ a, selected, onClick, relatedLabels }: {
  a: Anomaly; selected?: boolean; onClick?: () => void; relatedLabels?: string[];
}) {
  const imp = primaryImpact(a);
  return (
    <button
      onClick={onClick} aria-current={selected ? "true" : undefined} data-testid={`anomaly-${a.id}`}
      className={cn("w-full border-l-2 px-4 py-3 text-left transition-colors",
        selected ? "border-brand-600 bg-brand-50/60" : "border-transparent hover:bg-slate-50")}
    >
      <div className="flex items-center gap-2">
        <SeverityBadge severity={a.severity} />
        <span className="text-[11px] font-medium uppercase tracking-wide text-slate-400">{TYPE_LABEL[a.anomaly_type]}</span>
        <span className="ml-auto text-[11px] text-slate-400">{fmtDate(a.window_start)} – {fmtDate(a.window_end)}</span>
      </div>
      <div className="mt-1.5 text-sm font-medium text-slate-900">{headline(a)}</div>
      <div className="mt-0.5 truncate text-xs text-slate-500">{a.campaign_name}</div>
      <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-500">
        {imp && <span><span className="text-slate-400">{imp.label}</span> <span className="tabular font-medium text-slate-700">{imp.value}</span></span>}
        {relatedLabels && relatedLabels.length > 0 && <span>Also: {relatedLabels.join(", ")}</span>}
      </div>
    </button>
  );
}
