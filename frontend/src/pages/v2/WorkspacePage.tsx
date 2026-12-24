import { Check, FastForward } from "lucide-react";
import { useState } from "react";
import { useParams, useSearchParams } from "react-router-dom";
import { useV2, useV2Action, type CampaignDetail, type RoundDetail } from "../../api/v2";
import { BusyButton, Field, inputCls, OutcomeBadge, SimulationNote, StateBadge } from "../../components/v2/bits";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { Modal } from "../../components/ui/Modal";
import { PageHeader } from "../../components/ui/PageHeader";
import { Select } from "../../components/ui/Select";
import { Skeleton } from "../../components/ui/Skeleton";
import { cn } from "../../lib/cn";
import { OUTCOME, STEPS, stepOf, TERMINAL } from "../../lib/v2";
import { CausalTab } from "./CausalTab";
import { ExperimentsTab } from "./ExperimentsTab";
import { ReportTab } from "./ReportTab";
import { StrategyTab } from "./StrategyTab";
import { SummaryTab } from "./SummaryTab";
import { TimelineTab } from "./TimelineTab";

const TABS = [["workspace", "Workspace"], ["timeline", "Timeline"], ["causal", "Causal analysis"], ["strategies", "Strategies"], ["experiments", "Experiments"], ["report", "Report"]] as const;
export type TabKey = (typeof TABS)[number][0];

export default function WorkspacePage() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as TabKey) ?? "workspace";
  const c = useV2<CampaignDetail>(`/campaigns/${id}`);
  const rounds = c.data?.timeline ?? [];
  const wanted = params.get("round");
  const row = rounds.find((r) => String(r.round_number) === wanted) ?? rounds[rounds.length - 1];
  const round = useV2<RoundDetail>(row ? `/rounds/${row.id}` : null);
  const autonomy = useV2Action();
  const go = (next: { tab?: TabKey; round?: number | null }) => setParams((p) => { if (next.tab) p.set("tab", next.tab); if (next.round === null) p.delete("round"); else if (next.round !== undefined) p.set("round", String(next.round)); return p; }, { replace: true });
  if (c.error) return <><PageHeader title="Campaign" /><ErrorState message={c.error.message} onRetry={() => c.refetch()} /></>;
  if (!c.data) return <><PageHeader title="Campaign" /><Skeleton className="h-64" /></>;
  const r = round.data && row && round.data.id === row.id ? round.data : null;
  const isLast = !row || row.id === rounds[rounds.length - 1].id;
  return (
    <>
      <PageHeader title={c.data.name} description={`${c.data.profile_name}. Primary KPI: ${c.data.primary_kpi}. Data through ${c.data.data_through ?? "n/a"}.`}
        actions={<label className="flex items-center gap-2 text-xs text-slate-500">Autonomy
          <Select value={c.data.autonomy} disabled={autonomy.isPending} onChange={(e) => autonomy.mutate({ method: "PUT", path: `/campaigns/${id}/autonomy`, body: { autonomy: e.target.value } })}>
            <option value="L0">L0: read only</option><option value="L1">L1: recommend only</option><option value="L2">L2: run after approval</option>{c.data.source === "simulation" && <option value="L3">L3: automatic, simulation only</option>}
          </Select></label>} />
      {c.data.source === "simulation" && <SimulationNote />}
      {autonomy.error && <div className="mb-4"><ErrorState message={autonomy.error.message} /></div>}
      <NextStep campaign={c.data} round={isLast ? r : null} hasRounds={rounds.length > 0} viewing={isLast ? null : row!.round_number} go={go} />
      <div className="mb-5 mt-6 flex flex-wrap items-end justify-between gap-3 border-b border-slate-200">
        <div role="tablist" aria-label="Campaign views" className="flex flex-wrap gap-1">
          {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => go({ tab: k })} className={cn("-mb-px border-b-2 px-3 py-2 text-sm font-medium", tab === k ? "border-brand-600 text-brand-700" : "border-transparent text-slate-500 hover:text-slate-800")}>{l}</button>)}
        </div>
        {rounds.length > 0 && tab !== "timeline" && (
          <label className="mb-1.5 flex min-w-0 max-w-full items-center gap-2 text-xs text-slate-500">Round
            <Select value={row!.round_number} onChange={(e) => go({ round: Number(e.target.value) })}>{rounds.map((x) => <option key={x.id} value={x.round_number}>{x.round_number}{x.strategy ? `: ${x.strategy.label}` : x.kind === "baseline" ? ": observation only" : ""}</option>)}</Select>
          </label>
        )}
      </div>
      {rounds.length === 0 ? <Card className="px-6 py-10 text-center text-sm text-slate-600">Start the first round to analyze this campaign.</Card>
        : tab === "timeline" ? <TimelineTab campaign={c.data} go={go} />
        : tab === "report" ? <ReportTab campaign={c.data} round={row!.round_number} />
        : !r ? (round.error ? <ErrorState message={round.error.message} onRetry={() => round.refetch()} /> : <Skeleton className="h-64" />)
        : tab === "causal" ? <CausalTab round={r} />
        : tab === "strategies" ? <StrategyTab round={r} campaign={c.data} />
        : tab === "experiments" ? <ExperimentsTab round={r} campaign={c.data} />
        : <SummaryTab round={r} go={go} />}
    </>
  );
}

function NextStep({ campaign: c, round: r, hasRounds, viewing, go }: { campaign: CampaignDetail; round: RoundDetail | null; hasRounds: boolean; viewing: number | null; go: (n: { tab?: TabKey; round?: number | null }) => void }) {
  const act = useV2Action<RoundDetail>();
  const [ask, setAsk] = useState<null | "keep" | "stop" | "manual">(null);
  const [days, setDays] = useState(7);
  const step = (s: string, body?: object, tab?: TabKey) => act.mutate({ path: `/rounds/${r!.id}/${s}`, body }, { onSuccess: () => { setAsk(null); if (tab) go({ tab }); } });
  const busy = (s: string) => act.isPending && !!act.variables?.path.endsWith(s);
  const start = (kind: string) => act.mutate({ path: `/campaigns/${c.id}/rounds`, body: { kind } }, { onSuccess: () => go({ round: null, tab: "workspace" }) });
  const sim = c.source === "simulation";
  if (viewing !== null) return <Card className="flex items-center justify-between px-5 py-3 text-sm text-slate-600">You are viewing round {viewing}, which is closed.<Button size="sm" onClick={() => go({ round: null })}>Go to the current round</Button></Card>;
  if (hasRounds && !r) return <Skeleton className="h-24" />;
  const closed = !r || TERMINAL.includes(r.state);
  const s = r?.state;
  const B = (p: { on: string; children: string; primary?: boolean; body?: object; tab?: TabKey }) => <BusyButton variant={p.primary ? "primary" : "secondary"} busy={busy(p.on)} disabled={act.isPending} onClick={() => step(p.on, p.body, p.tab)}>{p.children}</BusyButton>;
  const last = r?.evaluations[r.evaluations.length - 1];
  const left = r?.experiment && last ? Math.max(0, last.result.planned_days - last.result.observed_days) : null;
  const keepable = r?.outcome === "VALIDATED_POSITIVE";
  const failed = r?.outcome === "VALIDATED_NEGATIVE" || r?.outcome === "GUARDRAIL_VIOLATION";
  const [text, buttons] = closed ? [r ? c.conclusions.next_step : "Compare the latest data with the reference window. No change is made.", <>
      {!r && <BusyButton disabled={act.isPending} onClick={() => start("baseline")}>Start with observation only</BusyButton>}
      <BusyButton variant="primary" busy={busy("rounds")} disabled={act.isPending} onClick={() => start("optimization")}>{r ? "Start next round" : "Start round"}</BusyButton></>]
    : s === "DATA_READY" ? [`Data from ${r!.observation_start} to ${r!.observation_end} is ready.`, <B on="analyze" primary>Analyze</B>]
    : s === "DIAGNOSED" ? [r!.error ?? `${r!.analysis?.incidents.length || "No"} incident${r!.analysis?.incidents.length === 1 ? "" : "s"} found.`, <><B on="close">Close without a change</B>{r!.kind !== "baseline" && <B on="propose" primary tab="strategies">Propose strategies</B>}</>]
    : s === "PENDING_APPROVAL" ? ["Review the strategies and approve one.", <><B on="propose" tab="strategies">Regenerate</B><Button variant="primary" onClick={() => go({ tab: "strategies" })}>Review strategies</Button></>]
    : s === "APPROVED" ? [sim ? "The approved change will run as a test in the simulation." : "Apply the approved change on your platform, then enter the date. Nothing is sent from here.", sim ? <B on="execute" primary tab="experiments">Run test</B> : <Button variant="primary" onClick={() => setAsk("manual")}>Record the change</Button>]
    : s === "OBSERVING" ? [left ? `${left} more days of data are needed.` : `The test needs ${r!.experiment?.plan.total_days ?? "more"} days including the learning period. Evaluate after that.`, <><Button onClick={() => setAsk("stop")}>Stop and roll back</Button><B on="evaluate" primary tab="experiments">Evaluate</B></>]
    : s === "EVALUATING" ? [`${OUTCOME[r!.outcome!]?.label}. ${OUTCOME[r!.outcome!]?.meaning}`, <><BusyButton variant={keepable ? "secondary" : "primary"} busy={busy("finish")} disabled={act.isPending} onClick={() => step("finish", { keep: false })}>Roll back</BusyButton>{!failed && <BusyButton variant={keepable ? "primary" : "secondary"} disabled={act.isPending} onClick={() => (keepable ? step("finish", { keep: true }) : setAsk("keep"))}>Keep the change</BusyButton>}</>]
    : s === "FAILED" ? [r!.error ?? "The last step failed.", <><B on="cancel">Cancel round</B><B on="retry" primary>Prepare retry</B></>]
    : ["Working on it.", null];
  const at = r ? stepOf(r.state) : -1;
  return (
    <Card>
      <div className="flex flex-wrap items-center justify-between gap-4 px-5 py-4">
        <div className="min-w-0">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-900">{r ? <>Round {r.round_number}<StateBadge state={r.state} />{r.outcome && <OutcomeBadge outcome={r.outcome} />}</> : "No rounds yet"}</div>
          <p className="mt-1 text-sm text-slate-600">{text}</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">{buttons}</div>
      </div>
      {r && (
        <ol className="flex flex-wrap gap-x-6 gap-y-1 border-t border-slate-100 px-5 py-2.5 text-xs" aria-label="Round progress">
          {STEPS.map((l, i) => <li key={l} aria-current={i === at ? "step" : undefined} className={cn("flex items-center gap-1.5", i === at ? "font-semibold text-brand-700" : i < at ? "text-slate-600" : "text-slate-400")}>{i < at && !closed ? <Check className="h-3 w-3" /> : null}{l}</li>)}
        </ol>
      )}
      {sim && (
        <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 px-5 py-2.5 text-xs text-slate-600">
          <FastForward className="h-3.5 w-3.5" />Simulated time
          <Select aria-label="Days to advance" className="py-1 text-xs" value={days} onChange={(e) => setDays(Number(e.target.value))}>{[1, 7, 14, 17].map((d) => <option key={d} value={d}>{d} {d === 1 ? "day" : "days"}</option>)}</Select>
          <BusyButton size="sm" busy={busy("advance")} disabled={act.isPending} onClick={() => act.mutate({ path: `/simulation/${c.id}/advance`, body: { days } })}>Advance</BusyButton>
        </div>
      )}
      {act.error && <div className="border-t border-slate-100 px-5 py-3"><ErrorState message={act.error.message} /></div>}
      {ask && <ReasonDialog kind={ask} busy={act.isPending} onClose={() => setAsk(null)} onSubmit={(v) => (ask === "manual" ? step("execute", { start_date: v }, "experiments") : ask === "keep" ? step("finish", { keep: true, reason: v }) : step("emergency-rollback", { reason: v }))} />}
    </Card>
  );
}

function ReasonDialog({ kind, busy, onClose, onSubmit }: { kind: "keep" | "stop" | "manual"; busy: boolean; onClose: () => void; onSubmit: (v: string) => void }) {
  const [v, setV] = useState("");
  const t = { keep: ["Keep an unproven change", "Reason", "Keep the change", "The test did not prove an improvement. Your reason is saved in the audit log."], stop: ["Stop the test", "Reason", "Stop and roll back", "The previous settings are restored. No result is recorded and nothing is learned."], manual: ["Record the change", "First day the change was live", "Save date", "Without a control group the result can only be observational."] }[kind];
  return (
    <Modal open onClose={onClose} title={t[0]} footer={<><Button onClick={onClose}>Cancel</Button><BusyButton variant="primary" busy={busy} disabled={!v.trim()} onClick={() => onSubmit(v)}>{t[2]}</BusyButton></>}>
      <p className="mb-4 text-sm text-slate-600">{t[3]}</p>
      <Field label={t[1]}><input autoFocus type={kind === "manual" ? "date" : "text"} className={inputCls} value={v} onChange={(e) => setV(e.target.value)} /></Field>
    </Modal>
  );
}
