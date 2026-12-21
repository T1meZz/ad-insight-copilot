import { useState } from "react";
import { useV2, useV2Action, type AuditEntry, type ConnectionRow, type Governance, type Platform } from "../../api/v2";
import { BusyButton, Field, inputCls, SimBadge, Table, Td } from "../../components/v2/bits";
import { Badge } from "../../components/ui/Badge";
import { Card, CardHeader } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { PageHeader } from "../../components/ui/PageHeader";
import { Select } from "../../components/ui/Select";
import { fmtTime, pretty } from "../../lib/v2";

export default function DspPage() {
  const conns = useV2<ConnectionRow[]>("/dsp/connections"), plats = useV2<Platform[]>("/dsp/platforms"), audit = useV2<AuditEntry[]>("/audit?limit=60");
  return (
    <>
      <PageHeader title="DSP Integration" description="Connections, data sync and the limits every action must pass. Real platforms are not connected and cannot be written to." />
      {conns.error && <div className="mb-4"><ErrorState message={conns.error.message} onRetry={() => conns.refetch()} /></div>}
      <div className="space-y-6">
        <Card><CardHeader title="Connections" subtitle="Each sync re-reads the last five days, because conversions arrive late" />
          {conns.data?.length === 0 ? <p className="px-5 py-6 text-sm text-slate-600">No campaigns yet. Create one under Optimization Campaigns.</p> : <ul className="divide-y divide-slate-100">{conns.data?.map((c) => <Conn key={c.id} c={c} />)}</ul>}</Card>
        <Limits />
        <Card><CardHeader title="Platforms" subtitle="One interface for every platform. Only the simulated one is implemented." />
          <Table label="Platforms" head={["Platform", "Status", "Read", "Write"]}>{plats.data?.map((p) => <tr key={p.platform}><Td className="font-medium">{p.name}</Td><Td>{p.status === "implemented" ? <SimBadge /> : <Badge>Planned</Badge>}</Td><Td>{p.read ? "Yes" : "No"}</Td><Td>{p.write ? "Simulation only" : "No"}</Td></tr>)}</Table></Card>
        <Card><CardHeader title="Audit log" subtitle="Latest 60 events in this workspace" /><div className="max-h-96 overflow-y-auto"><Table label="Audit log" head={["Time", "Event", "By", "Detail"]}>{audit.data?.map((a) => <tr key={a.id}><Td className="whitespace-nowrap">{fmtTime(a.created_at)}</Td><Td>{pretty(a.event.replace(".", " "))}</Td><Td>{a.actor}</Td><Td className="max-w-md truncate text-xs text-slate-500">{Object.entries(a.detail).filter(([, v]) => v != null).map(([k, v]) => `${k}: ${typeof v === "object" ? JSON.stringify(v) : v}`).join(", ")}</Td></tr>)}</Table></div></Card>
      </div>
    </>
  );
}

const FAILS = [["rate_limit", "Rate limit"], ["timeout", "Timeout"], ["unavailable", "Service unavailable"], ["timeout_after_commit", "Timeout after the change was applied"], ["rollback_failure", "Rollback fails"]];
function Conn({ c }: { c: ConnectionRow }) {
  const act = useV2Action();
  const [fail, setFail] = useState("rate_limit");
  const sim = c.environment === "simulation", j = c.jobs[0];
  const sync = (mode: string) => act.mutate({ path: `/campaigns/${c.campaign_id}/sync`, body: { mode } });
  return (
    <li className="px-5 py-4">
      <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-medium text-slate-900">{c.campaign_name}</span>{sim ? <SimBadge /> : <Badge>File</Badge>}<Badge tone={c.status === "connected" ? "success" : "danger"}>{c.status === "connected" ? "Connected" : `Degraded, ${c.consecutive_failures} failed`}</Badge>
        {sim && <div className="ml-auto flex flex-wrap items-center gap-2">
          <Select aria-label="Sync schedule" className="py-1 text-xs" value={c.sync_interval_minutes ?? ""} onChange={(e) => act.mutate({ method: "PUT", path: `/campaigns/${c.campaign_id}/schedule`, body: { interval_minutes: e.target.value ? Number(e.target.value) : null } })}><option value="">Manual sync only</option><option value="15">Every 15 minutes</option><option value="60">Every hour</option><option value="1440">Every day</option></Select>
          <BusyButton size="sm" disabled={act.isPending} onClick={() => sync("reconcile")}>Reconcile</BusyButton><BusyButton size="sm" disabled={act.isPending} onClick={() => sync("backfill")}>Backfill</BusyButton><BusyButton size="sm" variant="primary" busy={act.isPending} onClick={() => sync("incremental")}>Sync now</BusyButton></div>}
      </div>
      <p className="mt-1.5 text-xs text-slate-500">{c.rows.toLocaleString()} rows, data through {c.data_through ?? "n/a"}. Last sync {fmtTime(c.last_sync_at)}. {c.sync_interval_minutes ? `Next sync ${fmtTime(c.next_sync_at)} if the scheduler is enabled on the server.` : ""}</p>
      {j && <p className={`mt-1 text-xs ${j.status === "failed" ? "text-rose-700" : "text-slate-500"}`}>Last job: {j.mode}, {j.status}, {j.attempts} attempt{j.attempts === 1 ? "" : "s"}. {j.error ?? (j.mode === "reconcile" ? (j.result?.matched ? "Stored data matches the platform." : "Stored data differs from the platform. Run a backfill.") : `${j.result?.inserted ?? 0} new, ${j.result?.updated ?? 0} revised, ${j.result?.unchanged ?? 0} unchanged.`)}</p>}
      {act.error && <div className="mt-2"><ErrorState message={act.error.message} /></div>}
      {sim && <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">Test a failure<Select aria-label="Failure to simulate" className="py-1 text-xs" value={fail} onChange={(e) => setFail(e.target.value)}>{FAILS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select><BusyButton size="sm" disabled={act.isPending} onClick={() => act.mutate({ path: `/simulation/${c.campaign_id}/fail`, body: { kind: fail, times: 1 } })}>Fail the next call</BusyButton></div>}
    </li>);
}

const LIMITS: [string, string, "money" | "pct" | "num"][] = [["max_daily_budget", "Daily budget limit ($)", "money"], ["max_change_per_action", "Largest change per action (%)", "pct"], ["max_cumulative_change", "Largest total budget change (%)", "pct"], ["max_audience_expansion", "Largest audience expansion (%)", "pct"], ["min_observation_days", "Minimum days observed", "num"], ["cooldown_days", "Days between changes", "num"], ["max_actions_per_day", "Actions per day", "num"], ["circuit_breaker_failures", "Stop after failures in a row", "num"]];
function Limits() {
  const g = useV2<Governance>("/governance");
  const act = useV2Action();
  const [edit, setEdit] = useState<Record<string, number>>({});
  if (!g.data) return null;
  const cfg = g.data.config, stop = cfg.emergency_stop === true;
  const show = (k: string, t: string) => edit[k] ?? (t === "pct" ? Math.round(Number(cfg[k]) * 100) : Number(cfg[k]));
  const save = (over: Record<string, unknown> = {}) => act.mutate({ method: "PUT", path: "/governance", body: { config: { ...cfg, ...Object.fromEntries(LIMITS.map(([k, , t]) => [k, t === "pct" ? show(k, t) / 100 : show(k, t)])), ...over } } }, { onSuccess: () => setEdit({}) });
  return (
    <Card><CardHeader title="Governance" subtitle={`${cfg.label}, version ${g.data.version}. These limits are illustrative, not industry standards.`} action={<BusyButton size="sm" variant={stop ? "primary" : "secondary"} className={stop ? "" : "text-rose-700"} busy={act.isPending} onClick={() => save({ emergency_stop: !stop })}>{stop ? "Allow execution again" : "Stop all execution"}</BusyButton>} />
      {stop && <p className="border-b border-rose-100 bg-rose-50 px-5 py-2.5 text-sm text-rose-800">Emergency stop is on. No strategy can be approved or executed.</p>}
      <div className="grid gap-4 px-5 py-4 sm:grid-cols-2 lg:grid-cols-4">{LIMITS.map(([k, l, t]) => <Field key={k} label={l}><input type="number" min={0} className={inputCls} value={show(k, t)} onChange={(e) => setEdit({ ...edit, [k]: Number(e.target.value) })} /></Field>)}</div>
      {act.error && <div className="px-5 pb-4"><ErrorState message={act.error.message} /></div>}
      {Object.keys(edit).length > 0 && <div className="flex justify-end border-t border-slate-100 px-5 py-3"><BusyButton variant="primary" busy={act.isPending} onClick={() => save()}>Save limits</BusyButton></div>}
    </Card>);
}
