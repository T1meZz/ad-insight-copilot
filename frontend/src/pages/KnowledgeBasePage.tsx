import { Loader2, Plus, Search, Trash2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useDeleteKbDoc, useKbDoc, useKbDocs, useKbSearch, useKbStatus } from "../api/hooks";
import type { KBDocType } from "../api/types";
import { DOC_TYPE, DOC_TYPE_ORDER, FictionalBadge } from "../components/kb/labels";
import { Markdown } from "../components/kb/Markdown";
import { UploadKbDialog } from "../components/kb/UploadKbDialog";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card, CardHeader } from "../components/ui/Card";
import { ErrorState } from "../components/ui/ErrorState";
import { PageHeader } from "../components/ui/PageHeader";
import { Skeleton } from "../components/ui/Skeleton";
import { cn } from "../lib/cn";

const shortTitle = (t: string) => {
  const s = t.replace(/^Fictional case study: /, "").replace(/^Playbook — /, "");
  return s.charAt(0).toUpperCase() + s.slice(1);
};

function useDebounced<T>(v: T, ms = 300) {
  const [d, setD] = useState(v);
  useEffect(() => { const t = setTimeout(() => setD(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return d;
}

export default function KnowledgeBasePage() {
  const status = useKbStatus();
  const docs = useKbDocs();
  const [params, setParams] = useSearchParams();
  const [input, setInput] = useState(params.get("q") ?? "");
  const [types, setTypes] = useState<KBDocType[]>([]);
  const [uploadOpen, setUploadOpen] = useState(false);
  const query = useDebounced(input.trim());
  const search = useKbSearch(query, types);
  const del = useDeleteKbDoc();
  const selectedId = Number(params.get("doc")) || null;
  const doc = useKbDoc(selectedId);

  const grouped = useMemo(() => {
    const g: Partial<Record<KBDocType, typeof docs.data>> = {};
    for (const d of docs.data ?? []) (g[d.doc_type] ??= []).push(d);
    return g;
  }, [docs.data]);

  const open = (id: number) => {
    setParams((p) => { p.set("doc", String(id)); return p; }, { replace: true });
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const toggleType = (t: KBDocType) => setTypes((ts) => (ts.includes(t) ? ts.filter((x) => x !== t) : [...ts, t]));

  return (
    <>
      <PageHeader
        title="Knowledge Base"
        description="Metric definitions, optimization playbooks and fictional case studies that AI insights retrieve and cite."
        actions={<Button onClick={() => setUploadOpen(true)}><Plus className="h-4 w-4" />Add document</Button>}
      />
      {status.data && (
        <p className="mb-4 text-xs text-slate-500" data-testid="kb-status">
          {status.data.documents} documents · {status.data.indexed_chunks} indexed sections · embeddings: {status.data.embedding_model ?? "unavailable"} (runs locally)
          {" · "}Built-in documents were written for this demo. Case studies are fictional.
        </p>
      )}
      {status.data && !status.data.available && <div className="mb-4"><ErrorState message={`Search unavailable: ${status.data.error}`} /></div>}

      <div className="mb-5 flex flex-wrap items-center gap-2">
        <div className="relative min-w-[18rem] flex-1">
          <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={input} onChange={(e) => setInput(e.target.value)} aria-label="Search the knowledge base"
            placeholder="Ask in plain words, e.g. why did CTR drop on my video ads?"
            className="w-full rounded-lg border-0 py-2 pl-9 pr-9 text-sm shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-500"
          />
          {input && <button aria-label="Clear search" onClick={() => setInput("")} className="absolute right-2.5 top-2.5 text-slate-400 hover:text-slate-600"><X className="h-4 w-4" /></button>}
        </div>
        <div role="group" aria-label="Filter by type" className="flex flex-wrap gap-1">
          {DOC_TYPE_ORDER.filter((t) => grouped[t]?.length).map((t) => (
            <button key={t} aria-pressed={types.includes(t)} onClick={() => toggleType(t)}
              className={cn("rounded-md px-2.5 py-1.5 text-xs font-medium ring-1 ring-inset",
                types.includes(t) ? "bg-brand-50 text-brand-700 ring-brand-200" : "bg-white text-slate-600 ring-slate-300 hover:bg-slate-50")}>
              {DOC_TYPE[t].plural}
            </button>
          ))}
        </div>
      </div>

      <div className="grid items-start gap-5 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <Card className="overflow-hidden">
          {docs.error ? <div className="p-4"><ErrorState message={docs.error.message} /></div>
            : !docs.data ? <div className="p-4"><Skeleton className="h-80" /></div>
            : (
              <nav aria-label="Documents" className="max-h-[72vh] overflow-y-auto py-2">
                {DOC_TYPE_ORDER.filter((t) => grouped[t]?.length).map((t) => {
                  const { plural, Icon } = DOC_TYPE[t];
                  return (
                    <div key={t} className="mb-2">
                      <div className="flex items-center gap-1.5 px-4 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                        <Icon className="h-3.5 w-3.5" />{plural}<span className="ml-auto font-normal">{grouped[t]!.length}</span>
                      </div>
                      {grouped[t]!.map((d) => (
                        <button key={d.id} onClick={() => open(d.id)} aria-current={selectedId === d.id ? "true" : undefined}
                          className={cn("block w-full border-l-2 px-4 py-1.5 text-left text-sm",
                            selectedId === d.id ? "border-brand-600 bg-brand-50/60 text-slate-900" : "border-transparent text-slate-600 hover:bg-slate-50")}>
                          {shortTitle(d.title)}
                        </button>
                      ))}
                    </div>
                  );
                })}
              </nav>
            )}
        </Card>

        <div className="space-y-5">
          {selectedId && (
            <Card>
              {doc.error ? <div className="p-5"><ErrorState message={doc.error.message} /></div>
                : !doc.data ? <div className="p-5"><Skeleton className="h-96" /></div>
                : (
                  <>
                    <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 px-5 py-3">
                      <Badge tone="neutral">{DOC_TYPE[doc.data.doc_type].label}</Badge>
                      {doc.data.is_fictional && <FictionalBadge />}
                      <Badge tone={doc.data.source === "builtin" ? "brand" : "neutral"}>{doc.data.source === "builtin" ? "Built-in" : "Uploaded"}</Badge>
                      <span className="text-xs text-slate-400">{doc.data.chunk_count} indexed section{doc.data.chunk_count === 1 ? "" : "s"}</span>
                      {(doc.data.tags ?? []).map((t) => <span key={t} className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-500">{t}</span>)}
                      {doc.data.source === "upload" && (
                        <Button size="sm" variant="ghost" className="ml-auto text-rose-700" disabled={del.isPending}
                          onClick={() => del.mutate(doc.data!.id, { onSuccess: () => setParams((p) => { p.delete("doc"); return p; }) })}>
                          <Trash2 className="h-3.5 w-3.5" />Delete
                        </Button>
                      )}
                    </div>
                    <article className="px-6 py-5" data-testid="kb-document">
                      <Markdown original>{doc.data.content?.trim() ? (doc.data.content.startsWith("# ") ? doc.data.content : `# ${doc.data.title}\n\n${doc.data.content}`) : "_Empty document._"}</Markdown>
                    </article>
                  </>
                )}
            </Card>
          )}
          {query && (
            <Card>
              <CardHeader
                title={`Results for “${query}”`}
                subtitle={search.data ? `${search.data.hits.length} matching sections · semantic search (${search.data.embedding_model}) · ${Math.round(search.data.latency_ms)} ms` : "Searching…"}
              />
              {search.error ? <div className="p-4"><ErrorState message={search.error.message} /></div>
                : !search.data ? <div className="flex items-center gap-2 p-5 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Searching…</div>
                : search.data.hits.length === 0 ? <p className="px-5 py-8 text-center text-sm text-slate-500">No matching sections.</p>
                : (
                  <ol className="divide-y divide-slate-100" aria-label="Search results">
                    {search.data.hits.map((h) => (
                      <li key={h.chunk_id}>
                        <button onClick={() => open(h.document_id)} className="block w-full px-5 py-3 text-left hover:bg-slate-50">
                          <div className="flex items-center gap-2">
                            <Badge tone="neutral" className="whitespace-nowrap">{DOC_TYPE[h.doc_type].label}</Badge>
                            {h.is_fictional && <FictionalBadge />}
                            <span className="ml-auto shrink-0 text-[11px] text-slate-400" title="Cosine similarity between the query and this section">
                              similarity {h.score.toFixed(2)}
                            </span>
                          </div>
                          <div className="mt-1.5 text-sm font-medium text-slate-900">
                            {shortTitle(h.title)}{h.section && <span className="font-normal text-slate-500"> · {h.section}</span>}
                          </div>
                          <p className="mt-0.5 line-clamp-2 text-sm text-slate-600">{h.text.split("\n").slice(1).join(" ")}</p>
                        </button>
                      </li>
                    ))}
                  </ol>
                )}
            </Card>
          )}


          {!query && !selectedId && (
            <Card>
              <div className="px-6 py-10 text-center">
                <Search className="mx-auto mb-3 h-6 w-6 text-slate-300" />
                <h3 className="text-sm font-semibold text-slate-900">Search or pick a document</h3>
                <p className="mx-auto mt-1 max-w-md text-sm text-slate-500">
                  Search matches meaning, not just keywords. AI insights retrieve from this same index and cite the sections they use.
                </p>
              </div>
            </Card>
          )}
        </div>
      </div>
      <UploadKbDialog open={uploadOpen} onClose={() => setUploadOpen(false)} onUploaded={(d) => open(d.id)} />
    </>
  );
}
