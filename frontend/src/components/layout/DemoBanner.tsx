import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";

/** Shown only when the server runs as a public demo. */
export function DemoBanner() {
  const q = useQuery({ queryKey: ["demo-status"], queryFn: () => api<{ public_demo: boolean; idle_minutes: number }>("/demo/status"), retry: false, staleTime: Infinity });
  const reset = useMutation({ mutationFn: () => api("/demo/reset", { method: "POST" }), onSuccess: () => window.location.assign("/optimize") });
  const [ask, setAsk] = useState(false);
  if (!q.data?.public_demo) return null;
  const link = "font-medium text-brand-700 underline disabled:text-slate-400";
  return (
    <div role="note" className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-brand-200 bg-brand-50 px-4 py-2 sm:px-6 lg:px-8 text-sm text-slate-700">
      <span>Public demo with simulated data. Your changes are private to this browser and deleted after {q.data.idle_minutes} minutes without use. Do not enter real client data.</span>
      {ask
        ? <span className="flex gap-3"><button className={link} disabled={reset.isPending} onClick={() => reset.mutate()}>Delete my changes</button><button className={link} disabled={reset.isPending} onClick={() => setAsk(false)}>Cancel</button></span>
        : <button className={link} onClick={() => setAsk(true)}>Reset my demo</button>}
      {reset.error && <span role="alert" className="text-rose-700">{reset.error.message}</span>}
    </div>
  );
}
