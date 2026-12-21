import { CircleAlert, CircleCheck, CircleHelp, CircleX, FlaskConical, Loader2 } from "lucide-react";
import type { ComponentProps, ReactNode } from "react";
import type { Outcome, RoundState } from "../../api/v2";
import { cn } from "../../lib/cn";
import { formatChange } from "../../lib/format";
import { OUTCOME, STATE, TERMINAL } from "../../lib/v2";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";

const ICON = { success: CircleCheck, danger: CircleX, warning: CircleHelp, neutral: CircleAlert, brand: CircleAlert };

export function OutcomeBadge({ outcome }: { outcome: Outcome }) {
  const o = OUTCOME[outcome], Icon = ICON[o.tone];
  return <Badge tone={o.tone}><Icon className="h-3 w-3" />{o.label}</Badge>;
}
export const StateBadge = ({ state }: { state: RoundState }) => <Badge tone={state === "FAILED" ? "danger" : TERMINAL.includes(state) ? "neutral" : "brand"}>{STATE[state]}</Badge>;
export const SimBadge = () => <Badge tone="warning"><FlaskConical className="h-3 w-3" />Simulation</Badge>;

export function BusyButton({ busy, children, ...p }: ComponentProps<typeof Button> & { busy?: boolean }) {
  return <Button {...p} disabled={busy || p.disabled}>{busy && <Loader2 className="h-4 w-4 animate-spin" />}{children}</Button>;
}

export const SimulationNote = ({ children }: { children?: ReactNode }) => (
  <div className="mb-5 flex items-center gap-2.5 rounded-lg bg-amber-50 px-4 py-2.5 text-sm text-amber-900 ring-1 ring-inset ring-amber-200">
    <FlaskConical className="h-4 w-4 shrink-0" /><span><strong className="font-semibold">Simulation.</strong> {children ?? "All data and actions belong to the Mock DSP. No real ad account is connected."}</span>
  </div>
);

/** Point estimate with a 95% interval on a shared scale. The zero line means no effect. */
export function Interval({ lift, lo, hi, max, truth }: { lift: number | null; lo: number | null; hi: number | null; max: number; truth?: number | null }) {
  if (lift == null) return <span className="text-xs text-slate-400">No estimate</span>;
  const x = (v: number) => `${Math.min(100, Math.max(0, 50 + (v / max) * 50))}%`;
  const label = `${formatChange(lift)}${lo != null && hi != null ? `, 95% interval ${formatChange(lo)} to ${formatChange(hi)}` : ""}`;
  return (
    <div role="img" aria-label={label} title={label} className="relative h-5 w-full min-w-[8rem]">
      <span className="absolute inset-y-0 left-1/2 w-px bg-slate-300" />
      {lo != null && hi != null && <span className="absolute top-1/2 h-0.5 -translate-y-1/2 bg-[#257de0]" style={{ left: x(lo), width: `calc(${x(hi)} - ${x(lo)})` }} />}
      <span className="absolute top-1/2 h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-[#257de0] ring-2 ring-white" style={{ left: x(lift) }} />
      {truth != null && <span className="absolute top-1/2 h-4 w-0.5 -translate-x-1/2 -translate-y-1/2 bg-slate-900" style={{ left: x(truth) }} />}
    </div>
  );
}

export const Th = ({ children, right }: { children?: ReactNode; right?: boolean }) => <th scope="col" className={cn("whitespace-nowrap px-4 py-2 text-xs font-medium text-slate-500", right ? "text-right" : "text-left")}>{children}</th>;
export const Td = ({ children, right, className }: { children?: ReactNode; right?: boolean; className?: string }) => <td className={cn("px-4 py-2.5 align-top text-sm text-slate-700", right && "tabular text-right", className)}>{children}</td>;
export function Table({ head, children, label }: { head: (string | [string, "r"])[]; children: ReactNode; label: string }) {
  return (
    <div className="overflow-x-auto"><table className="w-full" aria-label={label}>
      <thead className="border-b border-slate-200"><tr>{head.map((h, i) => Array.isArray(h) ? <Th key={i} right>{h[0]}</Th> : <Th key={i}>{h}</Th>)}</tr></thead>
      <tbody className="divide-y divide-slate-100">{children}</tbody>
    </table></div>
  );
}
export const Field = ({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) => (
  <label className="block text-xs font-medium text-slate-600">{label}<div className="mt-1">{children}</div>{hint && <span className="mt-1 block font-normal text-slate-500">{hint}</span>}</label>
);
export const inputCls = "w-full rounded-lg border-0 bg-white px-2.5 py-1.5 text-sm text-slate-800 shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-500";
