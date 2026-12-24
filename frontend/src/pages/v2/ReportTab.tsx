import { Download, ExternalLink } from "lucide-react";
import { useState } from "react";
import { useV2, type CampaignDetail } from "../../api/v2";
import { useLang } from "../../i18n/core";
import { Markdown } from "../../components/kb/Markdown";
import { Card } from "../../components/ui/Card";
import { ErrorState } from "../../components/ui/ErrorState";
import { Select } from "../../components/ui/Select";
import { Skeleton } from "../../components/ui/Skeleton";

export function ReportTab({ campaign: c, round }: { campaign: CampaignDetail; round: number }) {
  const [kind, setKind] = useState("executive");
  const q = `/campaigns/${c.id}/report?kind=${kind}${kind === "round" ? `&round_number=${round}` : ""}${useLang() === "zh" ? "&lang=zh" : ""}`;
  const r = useV2<{ markdown: string }>(q);
  const link = "inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-sm font-medium text-slate-700 ring-1 ring-inset ring-slate-300 hover:bg-slate-50";
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <Select aria-label="Report type" value={kind} onChange={(e) => setKind(e.target.value)}><option value="executive">Executive summary</option><option value="lifecycle">Campaign lifecycle</option><option value="strategies">Strategy evaluation</option><option value="round">Round {round} only</option></Select>
        <a className={`${link} ml-auto`} href={`/api/v2${q}&format=md`}><Download className="h-4 w-4" />Markdown</a>
        <a className={link} href={`/api/v2${q}&format=html`} target="_blank" rel="noreferrer"><ExternalLink className="h-4 w-4" />Open to print or save as PDF</a>
      </div>
      <Card className="overflow-x-auto px-4 py-5 sm:px-8 sm:py-6">{r.error ? <ErrorState message={r.error.message} /> : r.data ? <Markdown>{r.data.markdown}</Markdown> : <Skeleton className="h-64" />}</Card>
    </div>
  );
}
