import { Database, Loader2, Upload } from "lucide-react";
import { useState } from "react";
import { useLoadDemo } from "../../api/hooks";
import { useDatasetContext } from "../../context/DatasetContext";
import { Button } from "../ui/Button";
import { Card } from "../ui/Card";
import { EmptyState } from "../ui/EmptyState";
import { ErrorState } from "../ui/ErrorState";
import { UploadDialog } from "./UploadDialog";

export function NoDataset() {
  const { setDatasetId } = useDatasetContext();
  const demo = useLoadDemo();
  const [open, setOpen] = useState(false);
  return (
    <Card>
      <EmptyState
        icon={Database}
        title="No data yet"
        description="Load the synthetic demo dataset (fictional brands, 12 campaigns, 90 days) or upload your own CSV / Excel export."
        action={
          <div className="flex flex-col items-center gap-3">
            <div className="flex gap-2">
              <Button variant="primary" disabled={demo.isPending}
                onClick={() => demo.mutate(undefined, { onSuccess: (r) => setDatasetId(r.dataset.id) })}>
                {demo.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Database className="h-4 w-4" />}
                Load Demo Dataset
              </Button>
              <Button onClick={() => setOpen(true)}><Upload className="h-4 w-4" />Upload data</Button>
            </div>
            <p className="text-xs text-slate-400">Demo data is synthetic and is not from any real advertising platform.</p>
            {demo.error && <ErrorState message={demo.error.message} />}
          </div>
        }
      />
      <UploadDialog open={open} onClose={() => setOpen(false)} onUploaded={(d) => setDatasetId(d.id)} />
    </Card>
  );
}

/** Wraps analytics pages: loading / error / empty, then children with a dataset guaranteed. */
export function RequireDataset({ children }: { children: React.ReactNode }) {
  const { dataset, isLoading, isError } = useDatasetContext();
  if (isLoading) return <Card><div className="flex items-center justify-center gap-2 py-16 text-sm text-slate-500"><Loader2 className="h-4 w-4 animate-spin" />Loading datasets…</div></Card>;
  if (isError) return <ErrorState message="Could not reach the backend. Is the API server running on port 8000?" />;
  if (!dataset) return <NoDataset />;
  return <>{children}</>;
}
