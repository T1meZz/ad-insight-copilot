import { Check, History, Pencil, RotateCcw, X } from "lucide-react";
import { useState } from "react";
import { useItemHistory, useReviewItem, type ReviewTarget } from "../../api/hooks";
import type { AIItemOut } from "../../api/types";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { ErrorState } from "../ui/ErrorState";

const STATUS = {
  draft: { tone: "neutral", label: "Draft — needs review" },
  in_review: { tone: "neutral", label: "In review" },
  approved: { tone: "success", label: "Approved" },
  rejected: { tone: "danger", label: "Rejected" },
  superseded: { tone: "neutral", label: "Superseded" },
} as const;

export function StatusBadge({ item }: { item: AIItemOut }) {
  const s = STATUS[item.status];
  return <Badge tone={s.tone}>{s.label}{item.edited && item.status !== "superseded" ? " · edited" : ""}</Badge>;
}

export function ValidationNote({ item }: { item: AIItemOut }) {
  const v = item.validation;
  if (!v) return null;
  if (v.passed) return null;
  const nums = (v.numeric_violations ?? []).map((n) => n.number)
    .concat((v.issues ?? []).map((i) => (typeof i === "string" ? i : i.number)));
  const refs = v.unknown_references ?? [];
  const contra = v.contradictions ?? [];
  return (
    <div role="alert" className="mt-2 rounded-md bg-rose-50 px-3 py-2 text-xs text-rose-800 ring-1 ring-inset ring-rose-200">
      <strong>Validation failed — approval blocked.</strong>{" "}
      {nums.length > 0 && <>Numbers not found in the facts: {nums.map((n) => `“${n}”`).join(", ")}. </>}
      {refs.length > 0 && <>Unknown references: {refs.join(", ")}. </>}
      {contra.length > 0 && <>{contra.join(" ")} </>}
      Edit the text so every number matches a fact, then approve.
    </div>
  );
}

export function ReviewControls({ item, target }: { item: AIItemOut; target: ReviewTarget }) {
  const review = useReviewItem(target);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(item.text);
  const [showHistory, setShowHistory] = useState(false);
  const hist = useItemHistory(item.id, showHistory);
  const act = (body: Parameters<typeof review.mutate>[0]["body"]) => review.mutate({ id: item.id, body }, { onSuccess: () => setEditing(false) });
  const canDecide = item.status === "draft" || item.status === "in_review";

  return (
    <div className="mt-3">
      {editing ? (
        <div className="space-y-2">
          <textarea aria-label="Edit text" value={draft} onChange={(e) => setDraft(e.target.value)} rows={6}
            className="w-full rounded-lg border-0 px-3 py-2 font-mono text-xs leading-relaxed shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-500" />
          <p className="text-[11px] text-slate-500">Numbers you type are checked against the same facts the AI was given.</p>
          <div className="flex gap-2">
            <Button size="sm" variant="primary" disabled={review.isPending} onClick={() => act({ action: "edit", text: draft })}>Save edit</Button>
            <Button size="sm" onClick={() => { setEditing(false); setDraft(item.text); }}>Cancel</Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap items-center gap-1.5">
          <StatusBadge item={item} />
          {canDecide && (
            <>
              <Button size="sm" variant="primary" disabled={review.isPending || !item.validation?.passed}
                title={item.validation?.passed ? "Approve this text" : "Fix validation issues first"}
                onClick={() => act({ action: "approve" })}><Check className="h-3.5 w-3.5" />Approve</Button>
              <Button size="sm" disabled={review.isPending} onClick={() => act({ action: "reject" })}><X className="h-3.5 w-3.5" />Reject</Button>
              <Button size="sm" variant="ghost" onClick={() => { setDraft(item.text); setEditing(true); }}><Pencil className="h-3.5 w-3.5" />Edit</Button>
            </>
          )}
          {(item.status === "approved" || item.status === "rejected") && (
            <Button size="sm" variant="ghost" disabled={review.isPending} onClick={() => act({ action: "reopen" })}><RotateCcw className="h-3.5 w-3.5" />Reopen</Button>
          )}
          <Button size="sm" variant="ghost" className="ml-auto text-slate-400" onClick={() => setShowHistory((v) => !v)} aria-expanded={showHistory}>
            <History className="h-3.5 w-3.5" />History
          </Button>
        </div>
      )}
      {review.error && <div className="mt-2"><ErrorState message={review.error.message} /></div>}
      {showHistory && (
        <ul className="mt-2 space-y-1 border-l-2 border-slate-100 pl-3 text-[11px] text-slate-500" aria-label="Review history">
          {(hist.data ?? []).length === 0 && <li>No review actions yet.</li>}
          {(hist.data ?? []).map((h) => (
            <li key={h.id}><span className="font-medium text-slate-700">{h.action}</span> by {h.reviewer} · {new Date(h.created_at).toLocaleString()}
              {h.comment && <> — {h.comment}</>}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
