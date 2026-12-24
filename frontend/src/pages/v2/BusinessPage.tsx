import { Plus, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ApiError } from "../../api/client";
import { useUploadLimits } from "../../api/server";
import { useV2, useV2Action, type CampaignSummary, type ImportReport, type MappingPreview, type MetricDef, type ProfileDef, type ProfileRow, type Unit } from "../../api/v2";
import { BusyButton, Field, inputCls, Table, Td } from "../../components/v2/bits";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { PageHeader } from "../../components/ui/PageHeader";
import { Select } from "../../components/ui/Select";
import { Skeleton } from "../../components/ui/Skeleton";
import { cn } from "../../lib/cn";
import { pretty } from "../../lib/v2";

export default function BusinessPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "profiles";
  const q = useV2<ProfileRow[]>("/profiles");
  return (
    <>
      <PageHeader title="Business Setup" description="Define what success means, then map your data to those definitions." />
      <div role="tablist" aria-label="Business setup" className="mb-5 flex gap-1 border-b border-slate-200">{[["profiles", "Business profiles"], ["import", "Import data"]].map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setParams({ tab: k })} className={cn("-mb-px border-b-2 px-3 py-2 text-sm font-medium", tab === k ? "border-brand-600 text-brand-700" : "border-transparent text-slate-500 hover:text-slate-800")}>{l}</button>)}</div>
      {q.error ? <ErrorState message={q.error.message} onRetry={() => q.refetch()} /> : !q.data ? <Skeleton className="h-64" /> : tab === "import" ? <Import profiles={q.data} /> : <Profiles rows={q.data} />}
    </>
  );
}

function Profiles({ rows }: { rows: ProfileRow[] }) {
  const [key, setKey] = useState(rows[0].profile_key);
  const row = rows.find((r) => r.profile_key === key) ?? rows[0];
  return (
    <div className="grid items-start gap-6 lg:grid-cols-[15rem_minmax(0,1fr)]">
      <Card><ul className="p-2">{rows.map((r) => <li key={r.profile_key}><button aria-current={r.profile_key === row.profile_key} onClick={() => setKey(r.profile_key)} className={cn("w-full rounded-lg px-3 py-2 text-left text-sm", r.profile_key === row.profile_key ? "bg-brand-50 font-medium text-brand-700" : "text-slate-700 hover:bg-slate-50")}>{r.definition.name}<span className="block text-xs font-normal text-slate-500">Version {r.version}</span></button></li>)}</ul></Card>
      <Editor key={`${row.profile_key}-${row.version}`} row={row} onSaved={setKey} />
    </div>);
}

function Editor({ row, onSaved }: { row: ProfileRow; onSaved: (k: string) => void }) {
  const [d, setD] = useState<ProfileDef>(row.definition);
  const act = useV2Action<ProfileRow>();
  const dirty = JSON.stringify(d) !== JSON.stringify(row.definition);
  const metric = (i: number, m: Partial<MetricDef>) => setD({ ...d, metrics: d.metrics.map((x, j) => (j === i ? { ...x, ...m, metric_definition_version: row.definition.metrics.some((o) => o.metric_id === x.metric_id) ? row.version + 1 : 1 } : x)) });
  const num = (k: keyof ProfileDef["windows"], l: string) => <Field label={l}><input type="number" min={0} className={inputCls} value={d.windows[k]} onChange={(e) => setD({ ...d, windows: { ...d.windows, [k]: Number(e.target.value) } })} /></Field>;
  const errs = act.error instanceof ApiError ? (act.error.detail as { errors?: string[] } | undefined)?.errors : undefined;
  const list = (v: string) => v.split(",").map((x) => x.trim()).filter(Boolean);
  const custom = () => { const k = `custom_${Date.now().toString(36)}`; act.mutate({ path: "/profiles", body: { ...d, profile_key: k, name: `${d.name} (copy)`, business_type: "custom" } }, { onSuccess: () => onSaved(k) }); };
  return (
    <div className="space-y-6">
      <Card><CardHeader title={d.name} subtitle="Saving creates a new version. Past rounds keep the version they used." action={<div className="flex gap-2"><BusyButton size="sm" disabled={act.isPending} onClick={custom}>Copy as custom profile</BusyButton><BusyButton size="sm" variant="primary" busy={act.isPending} disabled={!dirty} onClick={() => act.mutate({ path: "/profiles", body: d })}>Save version {row.version + 1}</BusyButton></div>} />
        {act.error && <div className="px-5 pt-4"><ErrorState message={errs?.join(" ") ?? act.error.message} /></div>}
        <div className="grid gap-4 px-5 py-4 sm:grid-cols-2 lg:grid-cols-4">
          <Field label="Name"><input className={inputCls} value={d.name} onChange={(e) => setD({ ...d, name: e.target.value })} /></Field>
          <Field label="Objective"><input className={inputCls} value={d.objective} onChange={(e) => setD({ ...d, objective: e.target.value })} /></Field>
          <Field label="Primary KPI"><Select className="w-full" value={d.primary_kpi} onChange={(e) => setD({ ...d, primary_kpi: e.target.value })}>{d.metrics.filter((m) => m.direction_of_improvement !== "neutral").map((m) => <option key={m.metric_id} value={m.metric_id}>{m.metric_name}</option>)}</Select></Field>
          <Field label="Smallest effect that matters (%)"><input type="number" min={0} className={inputCls} value={Math.round(d.min_business_lift * 1000) / 10} onChange={(e) => setD({ ...d, min_business_lift: Number(e.target.value) / 100 })} /></Field>
          {num("baseline_days", "Reference days")}{num("observation_days", "Observation days")}{num("learning_days", "Learning days")}{num("conversion_lag_days", "Days until conversions are complete")}
          <Field label="Funnel fields, in order"><input className={inputCls} value={d.funnel.map((s) => s.field).join(", ")} onChange={(e) => setD({ ...d, funnel: list(e.target.value).map((f) => d.funnel.find((s) => s.field === f) ?? { field: f, label: pretty(f) }) })} /></Field>
          <Field label="Other data fields"><input className={inputCls} value={d.extra_fields.join(", ")} onChange={(e) => setD({ ...d, extra_fields: list(e.target.value) })} /></Field>
          <Field label="Currency"><input className={inputCls} value={d.currency} onChange={(e) => setD({ ...d, currency: e.target.value.toUpperCase() })} /></Field>
          <Field label="Attribution window"><input className={inputCls} value={d.attribution_window} onChange={(e) => setD({ ...d, attribution_window: e.target.value })} /></Field>
        </div></Card>
      <Card><CardHeader title="Metrics" subtitle="Formulas use field names, numbers and + - * / with parentheses. Drivers express the same metric through other metrics." action={<Button size="sm" onClick={() => setD({ ...d, metrics: [...d.metrics, { metric_id: `metric_${d.metrics.length + 1}`, metric_name: "New metric", formula: "clicks / impressions", decomposition: null, unit: "ratio", direction_of_improvement: "higher", aggregation_method: "ratio_of_sums", anomaly_min_change: 0.15, metric_definition_version: 1, note: null }] })}><Plus className="h-3.5 w-3.5" />Add metric</Button>} />
        <Table label="Metric definitions" head={["Name", "Formula", "Drivers", "Unit", "Better when", ["Anomaly from (%)", "r"], ""]}>
          {d.metrics.map((m, i) => <tr key={i}><Td className="min-w-[10rem]"><input aria-label="Metric name" className={inputCls} value={m.metric_name} onChange={(e) => metric(i, { metric_name: e.target.value })} /><span className="mt-1 block font-mono text-[11px] text-slate-500">{m.metric_id}</span></Td>
            <Td className="min-w-[14rem]"><input aria-label={`Formula of ${m.metric_name}`} className={`${inputCls} font-mono text-xs`} value={m.formula} onChange={(e) => metric(i, { formula: e.target.value })} /></Td><Td className="min-w-[14rem]"><input aria-label={`Drivers of ${m.metric_name}`} className={`${inputCls} font-mono text-xs`} value={m.decomposition ?? ""} onChange={(e) => metric(i, { decomposition: e.target.value || null })} /></Td>
            <Td><Select aria-label="Unit" value={m.unit} onChange={(e) => metric(i, { unit: e.target.value as Unit })}>{["ratio", "currency", "multiple", "count", "number"].map((u) => <option key={u}>{u}</option>)}</Select></Td><Td><Select aria-label="Direction" value={m.direction_of_improvement} onChange={(e) => metric(i, { direction_of_improvement: e.target.value })}>{["higher", "lower", "neutral"].map((u) => <option key={u}>{u}</option>)}</Select></Td>
            <Td right><input aria-label="Anomaly threshold" type="number" className={`${inputCls} w-20`} value={Math.round(m.anomaly_min_change * 100)} onChange={(e) => metric(i, { anomaly_min_change: Number(e.target.value) / 100 })} /></Td><Td><button aria-label={`Remove ${m.metric_name}`} className="rounded p-1.5 text-slate-400 hover:bg-slate-100 hover:text-rose-600" onClick={() => setD({ ...d, metrics: d.metrics.filter((_, j) => j !== i) })}><Trash2 className="h-4 w-4" /></button></Td></tr>)}
        </Table></Card>
      <Card><CardHeader title="Guardrails" subtitle="A test fails if one of these gets worse than the limit" action={<Select aria-label="Add guardrail" value="" onChange={(e) => e.target.value && setD({ ...d, guardrails: [...d.guardrails, { metric_id: e.target.value, max_relative_harm: 0.1 }] })}><option value="">Add guardrail</option>{d.metrics.filter((m) => m.direction_of_improvement !== "neutral" && m.metric_id !== d.primary_kpi && !d.guardrails.some((g) => g.metric_id === m.metric_id)).map((m) => <option key={m.metric_id} value={m.metric_id}>{m.metric_name}</option>)}</Select>} />
        <ul className="divide-y divide-slate-100">{d.guardrails.map((g, i) => <li key={g.metric_id} className="flex items-center gap-3 px-5 py-2.5 text-sm"><span className="w-48">{d.metrics.find((m) => m.metric_id === g.metric_id)?.metric_name ?? g.metric_id}</span><input aria-label="Limit in percent" type="number" min={1} max={100} className={`${inputCls} w-20`} value={Math.round(g.max_relative_harm * 100)} onChange={(e) => setD({ ...d, guardrails: d.guardrails.map((x, j) => (j === i ? { ...x, max_relative_harm: Number(e.target.value) / 100 } : x)) })} /><span className="text-slate-500">% worse at most</span><button className="ml-auto text-xs text-slate-500 hover:text-rose-600" onClick={() => setD({ ...d, guardrails: d.guardrails.filter((_, j) => j !== i) })}>Remove</button></li>)}</ul></Card>
    </div>);
}

function Import({ profiles }: { profiles: ProfileRow[] }) {
  const [file, setFile] = useState<File | null>(null);
  const [key, setKey] = useState("ecommerce"), [name, setName] = useState(""), [into, setInto] = useState("");
  const [map, setMap] = useState<Record<string, string | null>>({});
  const [ok, setOk] = useState(false);
  const [tooBig, setTooBig] = useState(false);
  const limits = useUploadLimits(), nav = useNavigate(), first = useV2Action<{ id: number }>();
  // the usual next two clicks in one: start a round and compare the latest days with the first two weeks
  const analyze = (cid: number) => first.mutate({ path: `/campaigns/${cid}/rounds`, body: {} }, { onSuccess: (r) => first.mutate({ path: `/rounds/${r.id}/analyze` }, { onSuccess: () => nav(`/optimize/${cid}`) }) });
  const [meta, setMeta] = useState({ currency: "", fx_rate_to_profile: "", timezone: "", attribution_window: "", click_type: "link" });
  const camps = useV2<CampaignSummary[]>("/campaigns");
  const prev = useV2Action<MappingPreview>(), run = useV2Action<{ campaign_id: number; report: ImportReport }>();
  const prof = profiles.find((p) => p.profile_key === key)!.definition;
  const preview = (f: File, k: string) => { const b = new FormData(); b.append("file", f); b.append("profile_key", k); setOk(false); run.reset(); prev.mutate({ path: "/mapping/preview", body: b }, { onSuccess: (r) => setMap(r.suggested) }); };
  const submit = () => { const b = new FormData(); b.append("file", file!); b.append("profile_key", key); b.append("name", name || file!.name); b.append("mapping", JSON.stringify(map)); b.append("meta", JSON.stringify(Object.fromEntries(Object.entries(meta).filter(([, v]) => v !== "").map(([k, v]) => [k, k === "fx_rate_to_profile" ? Number(v) : v])))); b.append("confirmed", String(ok)); if (into) b.append("campaign_id", into); run.mutate({ path: "/mapping/import", body: b }); };
  const p = prev.data;
  const errs = run.error instanceof ApiError ? (run.error.detail as { details?: { mapping_errors?: { message: string }[] } } | undefined)?.details?.mapping_errors : undefined;
  const M = (k: keyof typeof meta, l: string, ph: string, hint?: string) => <Field label={l} hint={hint}><input className={inputCls} placeholder={ph} value={meta[k]} onChange={(e) => { setMeta({ ...meta, [k]: e.target.value }); setOk(false); }} /></Field>;
  return (
    <div className="space-y-6">
      <Card><CardHeader title="Choose a file" subtitle="One campaign per file: rows of several campaigns would be added together. One row per day and segment, with at least 24 days for an analysis."
        action={<a className="text-xs font-medium text-brand-700 hover:underline" href="/sample-campaign.csv" download>Download a sample file</a>} />
        <div className="grid items-end gap-4 px-5 py-4 sm:grid-cols-3">
          <Field label="Business profile"><Select className="w-full" value={key} onChange={(e) => { setKey(e.target.value); if (file) preview(file, e.target.value); }}>{profiles.map((x) => <option key={x.profile_key} value={x.profile_key}>{x.definition.name}</option>)}</Select></Field>
          <Field label="Import into"><Select className="w-full" value={into} onChange={(e) => setInto(e.target.value)}><option value="">A new campaign</option>{camps.data?.filter((c) => c.source === "upload" && c.profile_key === key).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
          <label className="inline-flex cursor-pointer items-center justify-center gap-2 rounded-lg px-3.5 py-2 text-sm font-medium text-slate-700 ring-1 ring-inset ring-slate-300 hover:bg-slate-50"><Upload className="h-4 w-4" />{file ? file.name : "Select file"}<input type="file" accept={limits.excel ? ".csv,.xlsx,.json" : ".csv,.json"} className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) setTooBig(f.size > limits.max_mb * 1024 * 1024); if (f && f.size <= limits.max_mb * 1024 * 1024) { setFile(f); setName(f.name.replace(/\.[^.]+$/, "")); preview(f, key); } }} /></label>
        </div><p className="px-5 pb-4 text-xs text-slate-500">{limits.excel ? "CSV, XLSX or JSON" : "CSV or JSON"}, up to {limits.max_mb} MB and {limits.max_rows.toLocaleString("en-US")} rows.</p>{tooBig && <div className="px-5 pb-4"><ErrorState message={`File is larger than ${limits.max_mb} MB.`} /></div>}{prev.error && <div className="px-5 pb-4"><ErrorState message={prev.error.message} /></div>}</Card>
      {p && file && <>
        <Card><CardHeader title="Match the columns" subtitle={`${p.rows.toLocaleString()} rows. Leave a field empty if the file does not have it: metrics that need it will be marked as missing.`} />
          <Table label="Field mapping" head={["Standard field", "Column in the file", "First value"]}>
            {p.targets.map((t) => <tr key={t}><Td>{pretty(t)}{["date", "impressions", "spend"].includes(t) && <Badge className="ml-2">Required</Badge>}</Td><Td><Select aria-label={`Column for ${t}`} value={map[t] ?? ""} onChange={(e) => { setMap({ ...map, [t]: e.target.value || null }); setOk(false); }}><option value="">Not in the file</option>{p.columns.map((c) => <option key={c} value={c} translate="no">{c}</option>)}</Select></Td><Td className="text-slate-500"><span translate="no">{map[t] ? p.sample[0]?.[map[t]!] ?? "" : ""}</span></Td></tr>)}
          </Table></Card>
        <Card><CardHeader title="Check the definitions" subtitle="Leave blank only if the file matches the profile. A mismatch blocks the import, because it would change what a metric means." />
          <div className="grid gap-4 px-5 py-4 sm:grid-cols-3 lg:grid-cols-5">{M("currency", "Currency in the file", prof.currency)}{M("fx_rate_to_profile", `Exchange rate to ${prof.currency}`, "1.0", "Needed if the currency differs")}{M("timezone", "Time zone of the days", prof.timezone)}{M("attribution_window", "Attribution window", prof.attribution_window)}<Field label="Clicks count"><Select className="w-full" value={meta.click_type} onChange={(e) => { setMeta({ ...meta, click_type: e.target.value }); setOk(false); }}><option value="link">Link clicks</option><option value="all">All clicks</option></Select></Field></div>
          <div className="flex flex-wrap items-center gap-3 border-t border-slate-100 px-5 py-3">{!into && <input aria-label="Campaign name" className={`${inputCls} max-w-xs`} value={name} onChange={(e) => setName(e.target.value)} />}<label className="flex items-center gap-2 text-sm text-slate-700"><input type="checkbox" checked={ok} onChange={(e) => setOk(e.target.checked)} />The mapping and definitions are correct</label><BusyButton className="ml-auto" variant="primary" busy={run.isPending} disabled={!ok} onClick={submit}>Import data</BusyButton></div>
          {run.error && <div className="px-5 pb-4"><ErrorState message={errs?.map((e) => e.message).join(" ") ?? run.error.message} /></div>}
          {run.data && <div className="border-t border-slate-100 px-5 py-4 text-sm text-slate-700">{run.data.report.rows_loaded.toLocaleString()} of {run.data.report.rows_total.toLocaleString()} rows imported, {run.data.report.date_min} to {run.data.report.date_max}. <div className="my-3 flex flex-wrap items-center gap-4"><BusyButton variant="primary" busy={first.isPending} onClick={() => analyze(run.data!.campaign_id)}>Analyze now</BusyButton><Link className="font-medium text-brand-700 hover:underline" to={`/optimize/${run.data.campaign_id}`}>Open the campaign</Link></div>{first.error && <ErrorState message={first.error.message} />}{run.data.report.issues.length > 0 && <ul className="mt-2 list-disc pl-5 text-slate-600">{run.data.report.issues.map((i) => <li key={i.code}>{i.message}: {i.count} row{i.count === 1 ? "" : "s"}{i.dropped ? ", removed" : ", kept"}</li>)}</ul>}</div>}</Card>
      </>}
    </div>);
}
