import { FileUp, Loader2 } from "lucide-react";
import { useRef, useState } from "react";
import { useUploadLimits } from "../../api/server";
import { usePreview, useUpload } from "../../api/hooks";
import type { Dataset } from "../../api/types";
import { Button } from "../ui/Button";
import { ErrorState } from "../ui/ErrorState";
import { Modal } from "../ui/Modal";
import { Select } from "../ui/Select";
import { QualityReportView } from "./QualityReportView";

const FIELDS: { key: string; label: string; required?: boolean; hint?: string }[] = [
  { key: "date", label: "Date", required: true },
  { key: "campaign_id", label: "Campaign ID", hint: "ID or name required" },
  { key: "campaign_name", label: "Campaign name", hint: "ID or name required" },
  { key: "impressions", label: "Impressions", required: true },
  { key: "clicks", label: "Clicks", required: true },
  { key: "spend", label: "Spend", required: true },
  { key: "conversions", label: "Conversions", required: true },
  { key: "revenue", label: "Revenue", hint: "optional — needed for ROAS" },
  { key: "ad_group", label: "Ad group" },
  { key: "channel", label: "Channel" },
  { key: "objective", label: "Objective" },
  { key: "region", label: "Region" },
  { key: "device", label: "Device" },
  { key: "creative_id", label: "Creative ID" },
];

export function missingFields(mapping: Record<string, string | null>): string[] {
  const miss = FIELDS.filter((f) => f.required && !mapping[f.key]).map((f) => f.label);
  if (!mapping.campaign_id && !mapping.campaign_name) miss.push("Campaign ID or name");
  return miss;
}

export function UploadDialog({ open, onClose, onUploaded }: {
  open: boolean; onClose: () => void; onUploaded: (ds: Dataset) => void;
}) {
  const limits = useUploadLimits();
  const [tooBig, setTooBig] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [mapping, setMapping] = useState<Record<string, string | null>>({});
  const [name, setName] = useState("");
  const [dragging, setDragging] = useState(false);
  const preview = usePreview();
  const upload = useUpload();

  const reset = () => { setTooBig(false); setFile(null); setMapping({}); setName(""); preview.reset(); upload.reset(); };
  const close = () => { reset(); onClose(); };

  const choose = (f: File | undefined) => {
    if (!f) return;
    setTooBig(f.size > limits.max_mb * 1024 * 1024);
    if (f.size > limits.max_mb * 1024 * 1024) return;
    upload.reset();
    setFile(f);
    setName(f.name.replace(/\.[^.]+$/, ""));
    preview.mutate(f, { onSuccess: (p) => setMapping(p.suggested_mapping) });
  };

  const missing = missingFields(mapping);
  const done = upload.data;

  return (
    <Modal
      open={open} onClose={close} wide title={done ? "Upload complete" : "Upload campaign data"}
      footer={done ? (
        <>
          <Button onClick={reset}>Upload another</Button>
          <Button variant="primary" onClick={() => { onUploaded(done); close(); }}>View dashboard</Button>
        </>
      ) : (
        <>
          <Button onClick={close}>Cancel</Button>
          <Button
            variant="primary"
            disabled={!preview.data || missing.length > 0 || upload.isPending}
            onClick={() => file && upload.mutate({ file, mapping, name: name || undefined })}
          >
            {upload.isPending && <Loader2 className="h-4 w-4 animate-spin" />}Import data
          </Button>
        </>
      )}
    >
      {done ? (
        done.quality_report && <QualityReportView report={done.quality_report} />
      ) : (
        <div className="space-y-5">
          <div
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); choose(e.dataTransfer.files[0]); }}
            className={`flex flex-col items-center rounded-lg border-2 border-dashed px-6 py-8 text-center transition-colors ${dragging ? "border-brand-500 bg-brand-50" : "border-slate-200"}`}
          >
            <FileUp className="mb-2 h-6 w-6 text-slate-400" />
            <p className="text-sm text-slate-700">
              {file ? <strong>{file.name}</strong> : "Drag a CSV or Excel file here, or"}{" "}
              <button className="font-medium text-brand-600 hover:text-brand-700" onClick={() => inputRef.current?.click()}>
                {file ? "choose another" : "browse"}
              </button>
            </p>
            <p className="mt-1 text-xs text-slate-500">{limits.excel ? ".csv, .xlsx" : ".csv"} · up to {limits.max_mb} MB / {limits.max_rows.toLocaleString("en-US")} rows · one row per day × campaign (× optional dimensions)</p>
            <p className="mt-1 text-xs"><a className="font-medium text-brand-700 hover:underline" href="/sample-campaign.csv" download>Download a sample file</a></p>
            {tooBig && <p role="alert" className="mt-2 text-xs text-rose-700">File is larger than {limits.max_mb} MB.</p>}
            <input
              ref={inputRef} type="file" accept={limits.excel ? ".csv,.xlsx,.xls" : ".csv"} className="hidden" data-testid="file-input"
              onChange={(e) => { choose(e.target.files?.[0]); e.target.value = ""; }}
            />
          </div>

          {preview.isPending && <p className="flex items-center gap-2 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Reading file…</p>}
          {preview.error && <ErrorState message={preview.error.message} />}
          {upload.error && <ErrorState message={upload.error.message} />}

          {preview.data && (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-600" htmlFor="ds-name">Dataset name</label>
                <input id="ds-name" value={name} onChange={(e) => setName(e.target.value)}
                  className="w-full rounded-lg border-0 px-3 py-1.5 text-sm shadow-sm ring-1 ring-inset ring-slate-300 focus:ring-2 focus:ring-brand-500" />
              </div>
              <div>
                <div className="mb-2 flex items-baseline justify-between">
                  <h3 className="text-sm font-semibold text-slate-900">Column mapping</h3>
                  <span className="text-xs text-slate-500">{preview.data.row_count.toLocaleString()} rows detected · columns were matched automatically, adjust if needed</span>
                </div>
                <div className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
                  {FIELDS.map((f) => (
                    <label key={f.key} className="flex items-center justify-between gap-3 text-sm">
                      <span className="text-slate-700">
                        {f.label}{f.required && <span className="text-rose-600"> *</span>}
                        {f.hint && <span className="block text-[11px] text-slate-400">{f.hint}</span>}
                      </span>
                      <Select
                        aria-label={`Map ${f.label}`} className="w-48"
                        value={mapping[f.key] ?? ""}
                        onChange={(e) => setMapping((m) => ({ ...m, [f.key]: e.target.value || null }))}
                      >
                        <option value="">— not mapped —</option>
                        {preview.data!.columns.map((c) => <option key={c} value={c}>{c}</option>)}
                      </Select>
                    </label>
                  ))}
                </div>
                {missing.length > 0 && (
                  <p className="mt-3 text-sm text-rose-700">Map the required fields to continue: {missing.join(", ")}.</p>
                )}
              </div>
              <div>
                <h3 className="mb-2 text-sm font-semibold text-slate-900">Preview</h3>
                <div className="overflow-x-auto rounded-lg ring-1 ring-slate-200">
                  <table className="min-w-full text-xs">
                    <thead className="bg-slate-50 text-left text-slate-500">
                      <tr>{preview.data.columns.map((c) => <th key={c} className="whitespace-nowrap px-3 py-2 font-medium">{c}</th>)}</tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {preview.data.sample.map((row, i) => (
                        <tr key={i}>{preview.data!.columns.map((c) => <td key={c} className="whitespace-nowrap px-3 py-1.5 text-slate-700">{row[c]}</td>)}</tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </div>
      )}
    </Modal>
  );
}
