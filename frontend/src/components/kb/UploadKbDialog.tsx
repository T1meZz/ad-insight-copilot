import { FileUp, Loader2 } from "lucide-react";
import { useRef, useState } from "react";
import { useUploadKbDoc } from "../../api/hooks";
import type { KBDoc, KBDocType } from "../../api/types";
import { Button } from "../ui/Button";
import { ErrorState } from "../ui/ErrorState";
import { Modal } from "../ui/Modal";
import { Select } from "../ui/Select";
import { DOC_TYPE, DOC_TYPE_ORDER } from "./labels";

export function UploadKbDialog({ open, onClose, onUploaded }: { open: boolean; onClose: () => void; onUploaded: (d: KBDoc) => void }) {
  const ref = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [docType, setDocType] = useState<KBDocType>("custom");
  const [fictional, setFictional] = useState(false);
  const up = useUploadKbDoc();
  const close = () => { setFile(null); setTitle(""); setDocType("custom"); setFictional(false); up.reset(); onClose(); };

  return (
    <Modal open={open} onClose={close} title="Add a document to the knowledge base"
      footer={<>
        <Button onClick={close}>Cancel</Button>
        <Button variant="primary" disabled={!file || up.isPending}
          onClick={() => file && up.mutate({ file, title: title || undefined, docType, isFictional: fictional }, { onSuccess: (d) => { onUploaded(d); close(); } })}>
          {up.isPending && <Loader2 className="h-4 w-4 animate-spin" />}Add document
        </Button>
      </>}>
      <div className="space-y-4">
        <div className="flex items-center gap-3 rounded-lg border-2 border-dashed border-slate-200 px-4 py-4">
          <FileUp className="h-5 w-5 text-slate-400" />
          <span className="flex-1 text-sm text-slate-700">{file ? <strong>{file.name}</strong> : "Markdown (.md) or plain text (.txt), up to 1 MB"}</span>
          <Button size="sm" onClick={() => ref.current?.click()}>{file ? "Change" : "Choose file"}</Button>
          <input ref={ref} type="file" accept=".md,.txt,.markdown" className="hidden" data-testid="kb-file-input"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) { setFile(f); setTitle(f.name.replace(/\.[^.]+$/, "")); } e.target.value = ""; }} />
        </div>
        <label className="block text-sm">
          <span className="mb-1 block text-xs font-medium text-slate-600">Title</span>
          <input value={title} onChange={(e) => setTitle(e.target.value)} aria-label="Title"
            className="w-full rounded-lg border-0 px-3 py-1.5 text-sm shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-500" />
        </label>
        <label className="block text-sm">
          <span className="mb-1 block text-xs font-medium text-slate-600">Type</span>
          <Select aria-label="Document type" value={docType} onChange={(e) => setDocType(e.target.value as KBDocType)} className="w-full">
            {DOC_TYPE_ORDER.map((t) => <option key={t} value={t}>{DOC_TYPE[t].label}</option>)}
          </Select>
        </label>
        <label className="flex items-center gap-2 text-sm text-slate-700">
          <input type="checkbox" checked={fictional} onChange={(e) => setFictional(e.target.checked)} className="rounded border-slate-300" />
          This document describes a fictional or illustrative case
        </label>
        <p className="text-xs text-slate-500">The text is split by "## " sections and embedded locally with {""}
          the knowledge base's embedding model. Nothing is sent to an external service.</p>
        {up.error && <ErrorState message={up.error.message} />}
      </div>
    </Modal>
  );
}
