import { CheckCircle2, Download, ExternalLink, FileText, Loader2, Lock, RefreshCw, Sparkles, Trash2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useCreateReport, useDeleteReport, useFilters, useReport, useReportAction, useReports } from "../api/hooks";
import type { ReportBundle, ReportSection } from "../api/types";
import { RequireDataset } from "../components/data/NoDataset";
import { SyntheticBanner } from "../components/data/SyntheticBanner";
import { EvidenceRow } from "../components/insight/Evidence";
import { ReviewControls, ValidationNote } from "../components/insight/ReviewControls";
import { Markdown } from "../components/kb/Markdown";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card, CardHeader } from "../components/ui/Card";
import { ErrorState } from "../components/ui/ErrorState";
import { PageHeader } from "../components/ui/PageHeader";
import { Skeleton } from "../components/ui/Skeleton";
import { useDatasetContext } from "../context/DatasetContext";
import { cn } from "../lib/cn";
import { fmtRange } from "../lib/format";

export const brandOf = (name: string) => (name.includes(" - ") ? name.split(" - ")[0] : name);

export default function ReportsPage() {
  return (
    <>
      <PageHeader title="Report Generator" description="Client-ready Campaign Performance Reports in English. Tables come straight from the data; narrative is AI-drafted, checked against the data and approved section by section." />
      <RequireDataset><ReportsContent /></RequireDataset>
    </>
  );
}

function ReportsContent() {
  const { dataset, range } = useDatasetContext();
  const [params, setParams] = useSearchParams();
  const selected = Number(params.get("report")) || null;
  const open = (id: number) => setParams((p) => { p.set("report", String(id)); return p; }, { replace: true });
  const list = useReports(dataset?.id ?? null);
  if (!dataset || !range) return null;
  return (
    <>
      <SyntheticBanner dataset={dataset} />
      <div className="grid items-start gap-5 xl:grid-cols-[22rem_minmax(0,1fr)]">
        <div className="space-y-5">
          <ReportForm onCreated={open} />
          <Card>
            <CardHeader title="Reports" subtitle="Most recent first" />
            {list.data?.length === 0 && <p className="px-5 py-6 text-sm text-slate-500">No reports yet.</p>}
            <ul className="divide-y divide-slate-100" aria-label="Reports">
              {(list.data ?? []).map((r) => (
                <li key={r.id}>
                  <button onClick={() => open(r.id)} aria-current={selected === r.id ? "true" : undefined}
                    className={cn("block w-full border-l-2 px-5 py-3 text-left", selected === r.id ? "border-brand-600 bg-brand-50/60" : "border-transparent hover:bg-slate-50")}>
                    <div className="flex items-center gap-2">
                      <span className="truncate text-sm font-medium text-slate-900">{r.client_name}</span>
                      <Badge tone={r.status === "final" ? "success" : "neutral"} className="ml-auto">{r.status === "final" ? "Final" : "Draft"}</Badge>
                    </div>
                    <div className="mt-0.5 text-xs text-slate-500">{fmtRange({ start: r.period_start, end: r.period_end })} · v{r.version} · {r.readiness.approved}/{r.readiness.total} approved</div>
                  </button>
                </li>
              ))}
            </ul>
          </Card>
        </div>
        {selected ? <ReportView id={selected} onDeleted={() => setParams((p) => { p.delete("report"); return p; })} /> : (
          <Card>
            <div className="px-6 py-12 text-center">
              <FileText className="mx-auto mb-3 h-6 w-6 text-slate-300" />
              <h3 className="text-sm font-semibold text-slate-900">Generate a report or open an existing one</h3>
              <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">
                Approved AI insights and recommendations flow into the report. Review anomalies on the AI Insights page first for the best result.
              </p>
            </div>
          </Card>
        )}
      </div>
    </>
  );
}

function ReportForm({ onCreated }: { onCreated: (id: number) => void }) {
  const { dataset, range } = useDatasetContext();
  const filters = useFilters(dataset?.id ?? null);
  const create = useCreateReport();
  const campaigns = useMemo(() => filters.data?.campaigns ?? [], [filters.data]);
  const brands = useMemo(() => [...new Set(campaigns.map((c) => brandOf(c.name)))], [campaigns]);
  const [chosen, setChosen] = useState<string[]>([]);
  const [client, setClient] = useState("");
  const clientTouched = useRef(false);   // a ref: an effect queued before the first keystroke must not clear the input
  const [start, setStart] = useState(range!.start);
  const [end, setEnd] = useState(range!.end);
  const [tone, setTone] = useState<"executive" | "detailed">("executive");

  useEffect(() => { setStart(range!.start); setEnd(range!.end); }, [range!.start, range!.end]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!clientTouched.current) {
      const b = [...new Set(campaigns.filter((c) => chosen.includes(c.id)).map((c) => brandOf(c.name)))];
      setClient(b.length === 1 ? b[0] : "");
    }
  }, [chosen, campaigns]);

  const toggleBrand = (b: string) => {
    const ids = campaigns.filter((c) => brandOf(c.name) === b).map((c) => c.id);
    const all = ids.every((i) => chosen.includes(i));
    setChosen((cur) => (all ? cur.filter((i) => !ids.includes(i)) : [...new Set([...cur, ...ids])]));
  };
  const toggle = (id: string) => setChosen((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));

  return (
    <Card>
      <CardHeader title="New report" subtitle="Choose the client's campaigns and the period" />
      <div className="space-y-4 px-5 py-4">
        <div>
          <div className="mb-1.5 text-xs font-medium text-slate-600">Campaigns</div>
          <div className="max-h-64 space-y-2 overflow-y-auto rounded-lg p-2 ring-1 ring-inset ring-slate-200" role="group" aria-label="Campaigns">
            {brands.map((b) => {
              const ids = campaigns.filter((c) => brandOf(c.name) === b);
              const all = ids.every((c) => chosen.includes(c.id));
              return (
                <div key={b}>
                  <label className="flex items-center gap-2 text-sm font-medium text-slate-800">
                    <input type="checkbox" checked={all} onChange={() => toggleBrand(b)} aria-label={`Brand ${b}`} className="rounded border-slate-300" />{b}
                  </label>
                  <div className="ml-6 mt-1 space-y-0.5">
                    {ids.map((c) => (
                      <label key={c.id} className="flex items-center gap-2 text-xs text-slate-600">
                        <input type="checkbox" checked={chosen.includes(c.id)} onChange={() => toggle(c.id)} aria-label={c.name} className="rounded border-slate-300" />
                        <span className="truncate">{c.name.replace(`${b} - `, "")}</span>
                      </label>
                    ))}
                  </div>
                </div>
              );
            })}
          </div>
          <p className="mt-1 text-[11px] text-slate-400">{chosen.length ? `${chosen.length} selected` : "None selected = all campaigns"}</p>
        </div>
        <label className="block text-sm">
          <span className="mb-1 block text-xs font-medium text-slate-600">Client name</span>
          <input value={client} onChange={(e) => { clientTouched.current = true; setClient(e.target.value); }} aria-label="Client name" placeholder="e.g. Lumelle Skincare"
            className="w-full rounded-lg border-0 px-3 py-1.5 text-sm shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-500" />
        </label>
        <div className="grid grid-cols-2 gap-2">
          <label className="text-xs text-slate-600">From
            <input type="date" aria-label="Report start" value={start} min={dataset!.date_min} max={dataset!.date_max} onChange={(e) => setStart(e.target.value)}
              className="mt-1 w-full rounded-lg border-0 py-1 text-xs shadow-sm ring-1 ring-inset ring-slate-300" />
          </label>
          <label className="text-xs text-slate-600">To
            <input type="date" aria-label="Report end" value={end} min={dataset!.date_min} max={dataset!.date_max} onChange={(e) => setEnd(e.target.value)}
              className="mt-1 w-full rounded-lg border-0 py-1 text-xs shadow-sm ring-1 ring-inset ring-slate-300" />
          </label>
        </div>
        <div role="group" aria-label="Tone" className="inline-flex rounded-lg bg-slate-100 p-0.5">
          {(["executive", "detailed"] as const).map((t) => (
            <button key={t} aria-pressed={tone === t} onClick={() => setTone(t)}
              className={cn("rounded-md px-3 py-1 text-xs font-medium", tone === t ? "bg-white text-slate-900 shadow-sm" : "text-slate-500")}>
              {t === "executive" ? "Executive" : "Detailed"}
            </button>
          ))}
        </div>
        {create.error && <ErrorState message={create.error.message} />}
        <Button variant="primary" className="w-full" disabled={!client.trim() || create.isPending || start > end}
          onClick={() => create.mutate({ dataset_id: dataset!.id, client_name: client.trim(), campaign_ids: chosen, start, end, tone }, { onSuccess: (b) => onCreated(b.id) })}>
          {create.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Sparkles className="h-4 w-4" />}Generate report
        </Button>
      </div>
    </Card>
  );
}

function SectionView({ s, report, factMap }: { s: ReportSection; report: ReportBundle; factMap: Map<string, ReportBundle["facts"][number]> }) {
  return (
    <section className="border-t border-slate-100 px-6 py-5 first:border-t-0" aria-label={s.title} data-testid={`section-${s.key}`}>
      <div className="mb-2 flex items-center gap-2">
        <h2 className="text-xs font-semibold uppercase tracking-wide text-slate-500">{s.title}</h2>
        {s.kind === "data"
          ? <Badge tone="neutral">Computed from data</Badge>
          : <Badge tone={report.meta?.is_mock ? "warning" : "brand"}>{report.meta?.is_mock ? "Mock LLM draft" : "AI draft"}</Badge>}
      </div>
      {s.kind === "data" ? <Markdown original>{s.markdown ?? ""}</Markdown> : s.item ? (
        <>
          <Markdown original>{s.item.text || "_Empty._"}</Markdown>
          <EvidenceRow ids={s.item.evidence.filter((e) => e.startsWith("F"))} facts={factMap} kb={new Map()} />
          {s.item.evidence.some((e) => /^[AR]\d+$/.test(e)) && (
            <p className="mt-1 text-[11px] text-slate-400">Also cites: {[...new Set(s.item.evidence.filter((e) => /^[AR]\d+$/.test(e)))].join(", ")} (A = anomaly, R = approved recommendation)</p>
          )}
          <ValidationNote item={s.item} />
          <ReviewControls item={s.item} target={{ type: "report", reportId: report.id }} />
        </>
      ) : <p className="text-sm text-slate-400">Section missing.</p>}
    </section>
  );
}

function ReportView({ id, onDeleted }: { id: number; onDeleted: () => void }) {
  const q = useReport(id);
  const action = useReportAction(id);
  const del = useDeleteReport();
  const b = q.data;
  const factMap = useMemo(() => new Map((b?.facts ?? []).map((f) => [f.id, f])), [b]);
  const top = useRef<HTMLDivElement>(null);
  const loaded = Boolean(b);
  useEffect(() => { if (loaded) top.current?.scrollIntoView?.({ behavior: "smooth", block: "start" }); }, [id, loaded]);
  if (q.error) return <ErrorState message={q.error.message} />;
  if (!b) return <Skeleton className="h-[32rem]" />;
  const r = b.readiness;
  return (
    <Card>
      <div ref={top} className="scroll-mt-20 border-b border-slate-100 px-6 py-4">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-lg font-semibold tracking-tight text-slate-900">{b.title}</h2>
          <Badge tone={b.status === "final" ? "success" : "neutral"}>{b.status === "final" ? <><CheckCircle2 className="h-3 w-3" />Final</> : "Draft"}</Badge>
          <span className="text-xs text-slate-400">v{b.version} · {b.tone}</span>
        </div>
        <p className="mt-0.5 text-sm text-slate-500">
          {b.client_name} · {fmtRange(b.period)}{b.compare_period && <> vs {fmtRange(b.compare_period)}</>}
        </p>
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-600" data-testid="readiness">
            {r.approved}/{r.total} AI-written sections approved{r.blocked_by_validation > 0 && ` · ${r.blocked_by_validation} blocked by validation`}
          </span>
          <div className="ml-auto flex flex-wrap gap-2">
            <Button size="sm" disabled={action.isPending} onClick={() => action.mutate("regenerate")}><RefreshCw className="h-3.5 w-3.5" />Regenerate narrative</Button>
            <Button size="sm" variant="primary" disabled={!r.ready || b.status === "final" || action.isPending}
              title={r.ready ? "Mark the report final" : "Approve every AI-written section first"} onClick={() => action.mutate("finalize")}>
              {r.ready ? <CheckCircle2 className="h-3.5 w-3.5" /> : <Lock className="h-3.5 w-3.5" />}Finalize
            </Button>
            <a href={`/api/reports/${b.id}/export?format=md`} className="inline-flex items-center gap-1.5 rounded-lg bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 shadow-sm ring-1 ring-inset ring-slate-300 hover:bg-slate-50">
              <Download className="h-3.5 w-3.5" />{b.status === "final" ? "Download .md" : "Download draft .md"}
            </a>
            <a href={`/api/reports/${b.id}/export?format=html&inline=true`} target="_blank" rel="noreferrer"
              className="inline-flex items-center gap-1.5 rounded-lg bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 shadow-sm ring-1 ring-inset ring-slate-300 hover:bg-slate-50">
              <ExternalLink className="h-3.5 w-3.5" />Printable HTML / PDF
            </a>
            <Button size="sm" variant="ghost" className="text-rose-700" disabled={del.isPending} onClick={() => del.mutate(b.id, { onSuccess: onDeleted })}>
              <Trash2 className="h-3.5 w-3.5" />Delete
            </Button>
          </div>
        </div>
        {action.error && <div className="mt-3"><ErrorState message={action.error.message} /></div>}
        {b.status !== "final" && (
          <p className="mt-3 rounded-md bg-slate-50 px-3 py-2 text-xs text-slate-600">
            Exports are watermarked <strong>DRAFT</strong> until every AI-written section is approved and the report is finalized. Editing or reopening a section of a final report returns it to draft.
          </p>
        )}
        {b.anomaly_count > 0 && b.approved_recommendation_count === 0 && (
          <p className="mt-2 rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-900 ring-1 ring-inset ring-amber-200">
            {b.anomaly_count} issue{b.anomaly_count > 1 ? "s" : ""} in this period, but no recommendations are approved yet.{" "}
            <Link to="/insights" className="font-medium underline">Review them in AI Insights</Link>, then regenerate the narrative.
          </p>
        )}
      </div>
      <article aria-label="Report">
        {b.sections.map((s) => <SectionView key={s.key} s={s} report={b} factMap={factMap} />)}
      </article>
    </Card>
  );
}
