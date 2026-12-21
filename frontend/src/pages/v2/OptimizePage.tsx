import { Plus, RefreshCcwDot } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useV2, useV2Action, type CampaignSummary, type ProfileRow } from "../../api/v2";
import { BusyButton, Field, inputCls, OutcomeBadge, SimBadge, StateBadge, Table, Td } from "../../components/v2/bits";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Card, CardHeader } from "../../components/ui/Card";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorState } from "../../components/ui/ErrorState";
import { Modal } from "../../components/ui/Modal";
import { PageHeader } from "../../components/ui/PageHeader";
import { Select } from "../../components/ui/Select";
import { Skeleton } from "../../components/ui/Skeleton";
import { formatChange } from "../../lib/format";
import { fmtUnit, toneOf } from "../../lib/v2";

const DEMOS = [["ecommerce", "E-commerce, five rounds"], ["app_acquisition", "Game installs"], ["lead_generation", "Lead generation"], ["brand_awareness", "Brand awareness"]] as const;
const LOWER = /CPA|CPI|Cost|CAC|CPL/;

export default function OptimizePage() {
  const nav = useNavigate();
  const list = useV2<CampaignSummary[]>("/campaigns");
  const run = useV2Action<CampaignSummary>();
  const [creating, setCreating] = useState(false);
  const demo = (k: string) => run.mutate({ path: `/demo/${k}` }, { onSuccess: (c) => nav(`/optimize/${c.id}?tab=timeline`) });
  const data = list.data ?? [];
  const waiting = data.filter((c) => c.current_round && ["PENDING_APPROVAL", "EVALUATING", "FAILED"].includes(c.current_round.state));
  const demoButtons = (
    <div className="flex flex-wrap items-center justify-center gap-2">{DEMOS.map(([k, l]) => <BusyButton key={k} size="sm" busy={run.isPending && run.variables?.path === `/demo/${k}`} disabled={run.isPending} onClick={() => demo(k)}>{l}</BusyButton>)}</div>
  );
  return (
    <>
      <PageHeader title="Optimization Campaigns" description="Each round diagnoses a campaign, tests one approved change and keeps only what the test supports."
        actions={<><Link to="/business?tab=import" className="px-2 text-sm font-medium text-brand-700 hover:underline">Import data</Link><Button variant="primary" onClick={() => setCreating(true)}><Plus className="h-4 w-4" />New simulated campaign</Button></>} />
      {(list.error || run.error) && <div className="mb-4"><ErrorState message={(list.error ?? run.error)!.message} onRetry={() => list.refetch()} /></div>}
      {waiting.length > 0 && (
        <p className="mb-4 rounded-lg bg-brand-50 px-4 py-2.5 text-sm text-brand-900 ring-1 ring-inset ring-brand-200">
          Waiting for you: {waiting.map((c, i) => <span key={c.id}>{i > 0 && ", "}<Link className="font-medium underline" to={`/optimize/${c.id}`}>{c.name}</Link></span>)}
        </p>
      )}
      <Card>
        {!list.data && !list.error ? <Skeleton className="m-5 h-40" /> : data.length === 0 ? (
          <EmptyState icon={RefreshCcwDot} title="No optimization campaigns yet" description="Load a simulated demo to see complete rounds, or create a campaign and run the loop yourself. Preparing a demo takes a few seconds." action={demoButtons} />
        ) : (
          <Table label="Campaigns" head={["Campaign", "Business", ["Primary KPI", "r"], ["Against reference", "r"], "Round", "Last test result", "Data through"]}>
            {data.map((c) => {
              const last = c.current_round;
              return (
                <tr key={c.id} className="hover:bg-slate-50">
                  <Td><Link to={`/optimize/${c.id}`} className="font-medium text-slate-900 hover:text-brand-700">{c.name}</Link><div className="mt-1">{c.source === "simulation" ? <SimBadge /> : <Badge>Uploaded file</Badge>}</div></Td>
                  <Td>{c.profile_name}</Td>
                  <Td right>{c.kpi ? <>{fmtUnit(c.kpi.value, c.kpi.unit)}<div className="text-xs text-slate-500">{c.kpi.name}</div></> : c.primary_kpi}</Td>
                  <Td right className={c.kpi ? toneOf(c.kpi.vs_reference, LOWER.test(c.kpi.name) ? "lower" : "higher") : ""}>{formatChange(c.kpi?.vs_reference)}</Td>
                  <Td>{last ? <><span className="mr-2">{last.round_number}</span><StateBadge state={last.state} /></> : "Not started"}</Td>
                  <Td>{c.last_outcome ? <OutcomeBadge outcome={c.last_outcome} /> : "None"}</Td>
                  <Td>{c.data_through ?? "No data"}</Td>
                </tr>
              );
            })}
          </Table>
        )}
      </Card>
      {data.length > 0 && <Card className="mt-6"><CardHeader title="Load a demo campaign" subtitle="Simulated data. The operator's choices are scripted; the results come from the simulator and the evaluation engine." action={demoButtons} /></Card>}
      {creating && <NewCampaign onClose={() => setCreating(false)} onDone={(id) => nav(`/optimize/${id}`)} />}
    </>
  );
}

function NewCampaign({ onClose, onDone }: { onClose: () => void; onDone: (id: number) => void }) {
  const profiles = useV2<ProfileRow[]>("/profiles");
  const run = useV2Action<CampaignSummary>();
  const [f, setF] = useState({ name: "", profile_key: "ecommerce", seed: 1, scenario: "conversion_drop" });
  return (
    <Modal open onClose={onClose} title="New simulated campaign" footer={<><Button onClick={onClose}>Cancel</Button><BusyButton variant="primary" busy={run.isPending} disabled={!f.name.trim()} onClick={() => run.mutate({ path: "/campaigns", body: f }, { onSuccess: (c) => onDone(c.id) })}>Create campaign</BusyButton></>}>
      <div className="space-y-4">
        {run.error && <ErrorState message={run.error.message} />}
        <Field label="Name"><input autoFocus className={inputCls} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
        <Field label="Business type"><Select className="w-full" value={f.profile_key} onChange={(e) => setF({ ...f, profile_key: e.target.value })}>{(profiles.data ?? []).filter((p) => ["ecommerce", "app_acquisition", "lead_generation", "brand_awareness"].includes(p.definition.business_type)).map((p) => <option key={p.profile_key} value={p.profile_key}>{p.definition.name}</option>)}</Select></Field>
        <Field label="Hidden market event" hint="Starts on day 15. The agent is not told about it."><Select className="w-full" value={f.scenario} onChange={(e) => setF({ ...f, scenario: e.target.value })}><option value="conversion_drop">Mobile conversion problem</option><option value="ctr_drop">Lower response to ads</option><option value="healthy">Nothing unusual</option></Select></Field>
        <Field label="Random seed" hint="The same seed gives the same market."><input type="number" min={0} className={inputCls} value={f.seed} onChange={(e) => setF({ ...f, seed: Number(e.target.value) })} /></Field>
      </div>
    </Modal>
  );
}
