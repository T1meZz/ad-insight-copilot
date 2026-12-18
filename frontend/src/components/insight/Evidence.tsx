import { Link } from "react-router-dom";
import type { FactOut, KbSource } from "../../api/types";

/** Evidence chip: a fact shows its exact value; a KB source links to the document. */
export function EvidenceChip({ id, facts, kb }: { id: string; facts: Map<string, FactOut>; kb: Map<string, KbSource> }) {
  const f = facts.get(id);
  if (f) {
    return (
      <span title={`${f.label}: ${f.display}`} className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-700">
        <span className="font-mono text-slate-400">{id}</span>{f.display}
      </span>
    );
  }
  const k = kb.get(id);
  if (k) {
    return (
      <Link to={`/knowledge?doc=${k.document_id}`} title={`${k.title}${k.section ? " — " + k.section : ""}`}
        className="inline-flex max-w-[16rem] items-center gap-1 rounded bg-brand-50 px-1.5 py-0.5 text-[11px] text-brand-700 hover:underline">
        <span className="font-mono text-brand-400">{id}</span>
        <span className="truncate">{k.title.replace(/^Fictional case study: /, "").replace(/^Playbook — /, "")}</span>
        {k.is_fictional && <span className="text-amber-700">(fictional)</span>}
      </Link>
    );
  }
  return <span className="rounded bg-rose-50 px-1.5 py-0.5 font-mono text-[11px] text-rose-700" title="Not found in the inputs">{id}?</span>;
}

export function EvidenceRow({ ids, facts, kb }: { ids: string[]; facts: Map<string, FactOut>; kb: Map<string, KbSource> }) {
  if (!ids.length) return null;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1">
      <span className="text-[11px] text-slate-400">Evidence:</span>
      {[...new Set(ids)].map((id) => <EvidenceChip key={id} id={id} facts={facts} kb={kb} />)}
    </div>
  );
}
