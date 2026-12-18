import { ArrowDownRight, ArrowUpRight, Minus } from "lucide-react";
import type { MetricKey } from "../../api/types";
import { cn } from "../../lib/cn";
import { changeTone, formatChange } from "../../lib/format";

const toneClass = { good: "text-emerald-700", bad: "text-rose-700", neutral: "text-slate-500" };

/** Direction is carried by arrow + sign; color only reinforces good/bad. */
export function ChangeChip({ metric, value, className }: { metric: MetricKey; value: number | null | undefined; className?: string }) {
  if (value == null) {
    return <span className={cn("text-xs text-slate-400", className)} aria-label="no comparison" title="No comparison available">—</span>;
  }
  const tone = changeTone(metric, value);
  const Icon = Math.abs(value) < 0.0005 ? Minus : value > 0 ? ArrowUpRight : ArrowDownRight;
  const label = `${formatChange(value)} vs previous period, ${tone === "neutral" ? "flat" : tone}`;
  return (
    <span className={cn("tabular inline-flex items-center gap-0.5 text-xs font-medium", toneClass[tone], className)} aria-label={label} title={label}>
      <Icon className="h-3.5 w-3.5" aria-hidden />
      {formatChange(value)}
    </span>
  );
}
