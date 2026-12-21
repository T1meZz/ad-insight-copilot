import { Check, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { useState } from "react";
import { useV2Action, type CampaignDetail, type RoundDetail, type Strategy } from "../../api/v2";
import { BusyButton, Field, inputCls } from "../../components/v2/bits";
import { Badge, type BadgeTone } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { Modal } from "../../components/ui/Modal";
import { Select } from "../../components/ui/Select";
import { formatChange } from "../../lib/format";
import { describeParams, METHOD, pretty, targetLabel } from "../../lib/v2";

const STATUS: Record<string, [string, BadgeTone]> = { proposed: ["Waiting for review", "brand"], approved: ["Approved", "success"], rejected: ["Rejected", "neutral"], blocked: ["Blocked by policy", "danger"] };

export function StrategyTab({ round: r, campaign }: { round: RoundDetail; campaign: CampaignDetail }) {
  const [adding, setAdding] = useState(false);
  const p = r.proposal, open = r.state === "PENDING_APPROVAL" || r.state === "DIAGNOSED";
  const issues = Object.entries(p?.validation.checks ?? {}).filter(([, v]) => v.length);
  return (
    <div className="space-y-5">
      {p && <div className="flex flex-wrap items-start justify-between gap-3 text-sm text-slate-700"><p className="max-w-3xl">{p.summary}</p><Badge tone={p.meta.is_mock ? "warning" : "brand"}>{p.meta.is_mock ? "Rule-based, no language model" : p.meta.model}</Badge></div>}
      {p && !p.ok && <div><ErrorState message={r.error ?? "The proposal failed validation."} /><ul className="mt-2 list-disc pl-8 text-sm text-slate-600">{issues.map(([k, v]) => <li key={k}>{pretty(k)}: {v.join("; ")}</li>)}</ul></div>}
      {r.strategies.length === 0 && (!p || p.ok) && <Card className="px-5 py-8 text-sm text-slate-600">{r.kind === "baseline" ? "This round only observed the campaign." : "No strategies yet."}</Card>}
      {[...r.strategies].sort((a, b) => (b.ranking?.score ?? -1) - (a.ranking?.score ?? -1)).map((s) => <StrategyCard key={s.id} s={s} canReview={r.state === "PENDING_APPROVAL" && ["proposed", "blocked"].includes(s.approval_status)} />)}
      {open && r.kind !== "baseline" && <Button onClick={() => setAdding(true)}>Add a strategy</Button>}
      {adding && <AddStrategy round={r} campaign={campaign} onClose={() => setAdding(false)} />}
    </div>
  );
}

function StrategyCard({ s, canReview }: { s: Strategy; canReview: boolean }) {
  const act = useV2Action();
  const [comment, setComment] = useState("");
  const e = s.evaluation_plan, pol = s.policy_result, st = s.approval_status === "proposed" && !canReview ? ["Not selected", "neutral" as BadgeTone] as [string, BadgeTone] : STATUS[s.approval_status] ?? [pretty(s.approval_status), "neutral" as BadgeTone];
  const review = (approve: boolean) => act.mutate({ path: `/strategies/${s.id}/review`, body: { approve, comment: comment || null } });
  return (
    <Card>
      <CardHeader title={`${s.label}: ${targetLabel(s.target_entity)}${describeParams(s.params) ? `, ${describeParams(s.params)}` : ""}`} subtitle={`${s.current_value} → ${s.proposed_value}`}
        action={<div className="flex gap-2"><Badge>{pretty(s.risk_level)} risk</Badge>{s.origin === "human" && <Badge>Added by a person</Badge>}<Badge tone={st[1]}>{st[0]}</Badge></div>} />
      <div className="grid gap-6 px-5 py-4 text-sm lg:grid-cols-3">
        <div><h4 className="font-medium text-slate-900">Why</h4><p className="mt-1 text-slate-600">{s.rationale} {s.expected_effect}</p>
          {s.evidence_ids.length > 0 && <p className="mt-2 text-xs text-slate-500">Evidence: {s.evidence_ids.join(", ")}</p>}
          {s.ranking && <p className="mt-2 text-xs text-slate-500" title={s.ranking.formula}>Rank score {s.ranking.score.toFixed(2)}. {s.ranking.validated_results ? `Success belief ${Math.round(s.ranking.success_belief * 100)}% from ${s.ranking.validated_results} validated result${s.ranking.validated_results > 1 ? "s" : ""}.` : "No validated results for this strategy yet."}{s.ranking.unproven_tests_here > 0 && ` Ranked lower: tested ${s.ranking.unproven_tests_here} time${s.ranking.unproven_tests_here > 1 ? "s" : ""} here without proof.`}</p>}</div>
        <div><h4 className="font-medium text-slate-900">How it is tested</h4><p className="mt-1 text-slate-600">{METHOD[e.method]}. {e.why}</p>
          <p className="mt-2 text-xs text-slate-500">{e.learning_days} learning days, then {e.analysis_days} days of measurement. {e.mde != null && `Smallest effect it can detect: about ${formatChange(e.mde).replace("+", "")}.`}</p><p className="mt-2 text-xs text-slate-500">Rollback: {s.rollback_plan}</p></div>
        <div><h4 className="flex items-center gap-1.5 font-medium text-slate-900">{pol?.passed ? <ShieldCheck className="h-4 w-4 text-emerald-600" /> : <ShieldAlert className="h-4 w-4 text-rose-600" />}Policy check</h4>
          {pol && <><p className="mt-1 text-slate-600">{pol.passed ? `All ${pol.rules.length} rules passed.` : `Failed: ${pol.failed.join(", ")}.`} <span className="text-xs text-slate-500">({pol.policy_label})</span></p>
            <details className="mt-2 text-xs text-slate-600" open={!pol.passed}><summary className="cursor-pointer font-medium text-brand-700">Rules</summary><ul className="mt-2 space-y-1">{pol.rules.map((x) => <li key={x.rule} className="flex gap-1.5">{x.passed ? <Check aria-label="Passed" className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" /> : <X aria-label="Failed" className="mt-0.5 h-3 w-3 shrink-0 text-rose-600" />}<span>{x.rule}: {x.detail}</span></li>)}</ul></details></>}</div>
      </div>
      {act.error && <div className="px-5 pb-4"><ErrorState message={act.error.message} /></div>}
      {canReview && <div className="flex flex-wrap items-center gap-2 border-t border-slate-100 px-5 py-3"><input aria-label="Comment" placeholder="Comment (optional)" className={`${inputCls} max-w-sm`} value={comment} onChange={(x) => setComment(x.target.value)} /><div className="ml-auto flex gap-2"><BusyButton disabled={act.isPending} onClick={() => review(false)}>Reject</BusyButton><BusyButton variant="primary" busy={act.isPending} onClick={() => review(true)}>Approve</BusyButton></div></div>}
      {s.approvals.length > 0 && <p className="border-t border-slate-100 px-5 py-2.5 text-xs text-slate-500">{s.approvals.map((a) => `${pretty(a.decision)} by ${a.reviewer}${a.comment ? `: ${a.comment}` : ""}`).join(". ")}</p>}
    </Card>
  );
}

const ACTIONS: [string, string, [number, number] | null][] = [["landing_page_fix", "Repair the landing or conversion page", null], ["creative_refresh", "Replace fatigued creatives", null], ["audience_expand", "Broaden the audience", [5, 50]], ["budget_change", "Change the daily budget", [-30, 30]], ["budget_reallocate", "Move budget between ad groups", [5, 30]], ["bid_adjust", "Change the bid multiplier", [-30, 30]], ["pause_ad_group", "Pause an ad group", null]];

function AddStrategy({ round, campaign, onClose }: { round: RoundDetail; campaign: CampaignDetail; onClose: () => void }) {
  const act = useV2Action();
  const names = campaign.settings.map((g) => g.name);
  const targets = ["campaign", ...new Set(campaign.settings.flatMap((g) => [g.device, g.audience])), ...names];
  const [f, setF] = useState({ action_type: "creative_refresh", target: "campaign", pct: 10, from: names[0] ?? "", to: names[1] ?? "", rationale: "" });
  const range = ACTIONS.find((a) => a[0] === f.action_type)![2], move = f.action_type === "budget_reallocate";
  const save = () => act.mutate({ path: `/rounds/${round.id}/strategies/add`, body: { action_type: f.action_type, target: move ? "campaign" : f.target, pct: range ? f.pct / 100 : null, from_group: move ? f.from : null, to_group: move ? f.to : null, incident: "none", rationale: f.rationale, evidence: [], expected_effect: "Decided by the test." } }, { onSuccess: onClose });
  const opts = (xs: string[]) => xs.map((x) => <option key={x}>{x}</option>);
  return (
    <Modal open onClose={onClose} title="Add a strategy" footer={<><Button onClick={onClose}>Cancel</Button><BusyButton variant="primary" busy={act.isPending} disabled={!f.rationale.trim()} onClick={save}>Add strategy</BusyButton></>}>
      <div className="space-y-4">
        {act.error && <ErrorState message={act.error.message} />}
        <Field label="Change"><Select className="w-full" value={f.action_type} onChange={(e) => setF({ ...f, action_type: e.target.value })}>{ACTIONS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
        {move ? <div className="grid grid-cols-2 gap-3"><Field label="From"><Select className="w-full" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })}>{opts(names)}</Select></Field><Field label="To"><Select className="w-full" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })}>{opts(names)}</Select></Field></div>
          : <Field label="Target"><Select className="w-full" value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })}>{opts(f.action_type === "pause_ad_group" ? names : targets)}</Select></Field>}
        {range && <Field label="Size (%)" hint={`Between ${range[0]} and ${range[1]}`}><input type="number" min={range[0]} max={range[1]} className={inputCls} value={f.pct} onChange={(e) => setF({ ...f, pct: Number(e.target.value) })} /></Field>}
        <Field label="Reason"><input className={inputCls} value={f.rationale} onChange={(e) => setF({ ...f, rationale: e.target.value })} /></Field>
      </div>
    </Modal>
  );
}
