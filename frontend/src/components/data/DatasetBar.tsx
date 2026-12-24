import { Calendar, Database, Upload } from "lucide-react";
import { useState } from "react";
import { PRESETS, useDatasetContext } from "../../context/DatasetContext";
import { cn } from "../../lib/cn";
import { addDays, fmtRange } from "../../lib/format";
import { Badge } from "../ui/Badge";
import { Button } from "../ui/Button";
import { Modal } from "../ui/Modal";
import { Select } from "../ui/Select";
import { QualityReportView } from "./QualityReportView";
import { UploadDialog } from "./UploadDialog";

/** Dataset selector + date range, shared by the analytics pages. */
export function DatasetBar() {
  const { datasets, dataset, setDatasetId, preset, setPreset, range, setCustomRange } = useDatasetContext();
  const [uploadOpen, setUploadOpen] = useState(false);
  const [qualityOpen, setQualityOpen] = useState(false);
  if (!dataset || !range) return null;
  const days = Math.round((Date.parse(range.end) - Date.parse(range.start)) / 864e5) + 1;

  return (
    <div className="mb-5 flex flex-wrap items-center gap-3">
      <div className="flex max-w-full flex-wrap items-center gap-2">
        <Database className="h-4 w-4 text-slate-400" />
        <Select aria-label="Dataset" value={dataset.id} onChange={(e) => setDatasetId(Number(e.target.value))} className="max-w-xs">
          {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </Select>
        {dataset.is_synthetic ? <Badge tone="warning">Synthetic</Badge> : <Badge tone="neutral">Uploaded</Badge>}
        <button className="text-xs text-slate-500 underline-offset-2 hover:text-slate-800 hover:underline" onClick={() => setQualityOpen(true)}>
          {dataset.row_count.toLocaleString()} rows · data quality
        </button>
      </div>

      <div className="ml-auto flex flex-wrap items-center gap-2">
        <div role="group" aria-label="Date range" className="inline-flex rounded-lg bg-white p-0.5 shadow-sm ring-1 ring-inset ring-slate-300">
          {PRESETS.map((p) => (
            <button
              key={p.key} aria-pressed={preset === p.key} onClick={() => setPreset(p.key)}
              className={cn("rounded-md px-2.5 py-1 text-xs font-medium",
                preset === p.key ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-50")}
            >
              {p.label}
            </button>
          ))}
        </div>
        <div className="flex items-center gap-1.5 text-sm">
          <Calendar className="h-4 w-4 text-slate-400" />
          <input type="date" aria-label="Start date" min={dataset.date_min} max={dataset.date_max} value={range.start}
            onChange={(e) => e.target.value && setCustomRange(e.target.value, range.end)}
            className="rounded-lg border-0 py-1 text-xs shadow-sm ring-1 ring-inset ring-slate-300" />
          <span className="text-slate-400">→</span>
          <input type="date" aria-label="End date" min={dataset.date_min} max={dataset.date_max} value={range.end}
            onChange={(e) => e.target.value && setCustomRange(range.start, e.target.value)}
            className="rounded-lg border-0 py-1 text-xs shadow-sm ring-1 ring-inset ring-slate-300" />
        </div>
        <Button onClick={() => setUploadOpen(true)}><Upload className="h-4 w-4" />Upload data</Button>
      </div>

      <p className="w-full text-xs text-slate-500">
        Showing {fmtRange(range)} · {range.start > dataset.date_min
          ? `compared with the previous ${days} days${addDays(range.start, -days) < dataset.date_min ? " (partly before the dataset starts)" : ""}.`
          : "no earlier data in this dataset to compare against."}{" "}
        Dataset covers {fmtRange({ start: dataset.date_min, end: dataset.date_max })}.
      </p>

      <UploadDialog open={uploadOpen} onClose={() => setUploadOpen(false)} onUploaded={(d) => setDatasetId(d.id)} />
      <Modal open={qualityOpen} onClose={() => setQualityOpen(false)} title={`Data quality — ${dataset.name}`} wide>
        {dataset.quality_report ? <QualityReportView report={dataset.quality_report} /> : <p className="text-sm text-slate-500">No report.</p>}
      </Modal>
    </div>
  );
}
