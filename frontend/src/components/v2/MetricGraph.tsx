import { useMemo, useState } from "react";
import type { Graph, Hypothesis, Incident } from "../../api/v2";
import { formatChange } from "../../lib/format";
import { fmtUnit, toneOf } from "../../lib/v2";

const W = 156, H = 54, GX = 60, GY = 14;

/** Solid lines are formulas (confirmed arithmetic). Dashed lines are hypotheses (not verified). */
export function MetricGraph({ graph, incidents, hypotheses }: { graph: Graph; incidents: Incident[]; hypotheses: Hypothesis[] }) {
  const root = incidents[0]?.root_metric ?? graph.nodes.find((n) => n.is_primary_kpi)?.metric_id ?? graph.nodes[0]?.metric_id;
  const [picked, setPicked] = useState<string | null>(null);
  const sel = picked ?? root;
  const g = useMemo(() => {
    const deps = Object.fromEntries(graph.nodes.map((n) => [n.metric_id, n.dependencies]));
    const down = (id: string): string[] => graph.nodes.filter((n) => n.dependencies.includes(id)).flatMap((n) => [n.metric_id, ...down(n.metric_id)]);
    const up = (id: string): string[] => (deps[id] ?? []).flatMap((d) => [d, ...up(d)]);
    const linked = graph.nodes.filter((n) => n.dependencies.length || down(n.metric_id).length);
    const depth = (id: string): number => (deps[id]?.length ? 1 + Math.max(...deps[id].map(depth)) : 0);
    const cols: string[][] = [];
    linked.forEach((n) => (cols[depth(n.metric_id)] ??= []).push(n.metric_id));
    const hyp = hypotheses.filter((h) => incidents.some((i) => i.key === h.incident));
    const off = hyp.length ? W + GX : 0;
    const rows = Math.max(...cols.map((c) => c.length), hyp.length, 1);
    const y = (i: number, n: number) => ((rows - n) / 2 + i) * (H + GY);
    const pos: Record<string, { x: number; y: number }> = {};
    cols.forEach((c, ci) => c.forEach((id, i) => { pos[id] = { x: off + ci * (W + GX), y: y(i, c.length) }; }));
    return { pos, up, down, hyp: hyp.map((h, i) => ({ h, x: 0, y: y(i, hyp.length), to: incidents.find((x) => x.key === h.incident)!.root_metric })), width: off + cols.length * (W + GX) - GX, height: rows * (H + GY) - GY, loose: graph.nodes.filter((n) => !linked.includes(n)) };
  }, [graph, incidents, hypotheses]);
  const near = new Set([sel, ...g.up(sel), ...g.down(sel)]);
  const node = graph.nodes.find((n) => n.metric_id === sel);
  const curve = (a: { x: number; y: number }, b: { x: number; y: number }) => `M${a.x + W},${a.y + H / 2} C${a.x + W + GX / 2},${a.y + H / 2} ${b.x - GX / 2},${b.y + H / 2} ${b.x},${b.y + H / 2}`;
  return (
    <div>
      <div className="flex flex-wrap items-center gap-5 px-5 pt-3 text-[11px] text-slate-600">
        <span className="flex items-center gap-1.5"><svg width="24" height="4" aria-hidden><line x2="24" y1="2" y2="2" stroke="#64748b" strokeWidth="1.5" /></svg>Formula (confirmed arithmetic)</span>
        <span className="flex items-center gap-1.5"><svg width="24" height="4" aria-hidden><line x2="24" y1="2" y2="2" stroke="#64748b" strokeWidth="1.5" strokeDasharray="4 3" /></svg>Hypothesis (not verified)</span>
        <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-sm bg-rose-50 ring-1 ring-rose-400" />Anomaly</span>
      </div>
      <div className="overflow-x-auto px-5 py-4">
        <svg viewBox={`-2 -2 ${g.width + 4} ${g.height + 4}`} width={g.width + 4} height={g.height + 4} role="group" aria-label="Metric graph">
          {graph.edges.map((e) => g.pos[e.from] && g.pos[e.to] && <path key={`${e.from}-${e.to}`} d={curve(g.pos[e.from], g.pos[e.to])} fill="none" stroke={near.has(e.from) && near.has(e.to) ? "#475569" : "#dbe1e8"} strokeWidth="1.5" />)}
          {g.hyp.map(({ x, y, to }, i) => g.pos[to] && <path key={i} d={curve({ x, y }, g.pos[to])} fill="none" stroke="#64748b" strokeWidth="1.5" strokeDasharray="4 3" />)}
          {g.hyp.map(({ h, x, y }, i) => (
            <foreignObject key={i} x={x} y={y} width={W} height={H}><div title={h.explanation} className="flex h-full items-center rounded-md border border-dashed border-slate-400 bg-white px-2 text-[11px] leading-tight text-slate-700"><span className="line-clamp-3">{h.title}</span></div></foreignObject>
          ))}
          {graph.nodes.filter((n) => g.pos[n.metric_id]).map((n) => {
            const p = g.pos[n.metric_id];
            return (
              <foreignObject key={n.metric_id} x={p.x} y={p.y} width={W} height={H}>
                <button onClick={() => setPicked(n.metric_id)} aria-pressed={sel === n.metric_id} aria-label={`${n.metric_name}, ${formatChange(n.change)}${n.anomalous ? ", anomaly" : ""}`}
                  className={`h-full w-full rounded-md border px-2 py-1 text-left ${n.anomalous ? "border-rose-400 bg-rose-50" : "border-slate-300 bg-white"} ${sel === n.metric_id ? "outline outline-2 -outline-offset-1 outline-[#257de0]" : near.has(n.metric_id) ? "" : "opacity-50"}`}>
                  <span className="block truncate text-[11px] font-medium text-slate-600">{n.metric_name}{n.is_primary_kpi ? " (KPI)" : ""}</span>
                  <span className="tabular flex items-baseline justify-between text-[13px] font-semibold text-slate-900">{fmtUnit(n.current, n.unit)}<span className={`text-[11px] font-medium ${toneOf(n.change, n.direction_of_improvement)}`}>{formatChange(n.change)}</span></span>
                </button>
              </foreignObject>
            );
          })}
        </svg>
      </div>
      {node && (
        <dl className="grid gap-x-8 gap-y-2 border-t border-slate-100 px-5 py-4 text-sm sm:grid-cols-2" aria-label="Selected metric">
          <Item k="Metric" v={`${node.metric_name} (definition v${node.metric_definition_version})`} />
          <Item k="Formula" v={node.formula} mono />
          <Item k="Drivers" v={node.decomposition ?? "None in this data"} mono={!!node.decomposition} />
          <Item k="Affects" v={g.down(sel).map((d) => graph.nodes.find((n) => n.metric_id === d)?.metric_name).filter((x, i, a) => a.indexOf(x) === i).join(", ") || "Nothing downstream"} />
          <Item k="Better when" v={node.direction_of_improvement === "neutral" ? "Depends on context" : node.direction_of_improvement} />
          {node.note && <Item k="Note" v={node.note} />}
        </dl>
      )}
      {(g.loose.length > 0 || graph.unavailable.length > 0) && (
        <p className="border-t border-slate-100 px-5 py-3 text-xs text-slate-500">
          {g.loose.length > 0 && <>Not linked by a formula: {g.loose.map((n) => `${n.metric_name} ${formatChange(n.change)}`).join(", ")}. </>}
          {graph.unavailable.length > 0 && <>Not computed: {graph.unavailable.map((u) => `${u.metric_name} (needs ${u.missing_fields.join(", ")})`).join("; ")}.</>}
        </p>
      )}
    </div>
  );
}
const Item = ({ k, v, mono }: { k: string; v: string; mono?: boolean }) => <div className="flex gap-3"><dt className="w-24 shrink-0 text-slate-500">{k}</dt><dd className={mono ? "font-mono text-xs leading-5 text-slate-800" : "text-slate-800"}>{v}</dd></div>;
