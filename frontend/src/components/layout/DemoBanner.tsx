import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import { useServerStatus } from "../../api/server";

/** Shown only when the server runs as a public demo. */
export function DemoBanner() {
  const q = useServerStatus();
  const reset = useMutation({ mutationFn: () => api("/demo/reset", { method: "POST" }), onSuccess: () => window.location.assign("/optimize") });
  const [ask, setAsk] = useState(false);
  if (!q.data?.public_demo) return null;
  const link = "font-medium text-brand-700 underline disabled:text-slate-400";
  return (
    <div role="note" className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b border-brand-200 bg-brand-50 px-4 py-2 sm:px-6 lg:px-8 text-sm text-slate-700">
      <span>Public demo with simulated data. Your files and changes are visible only in this browser and deleted after {q.data.idle_minutes} minutes without use. Remove names and other confidential details before you upload.</span>
      {ask
        ? <span className="flex gap-3"><button className={link} disabled={reset.isPending} onClick={() => reset.mutate()}>Delete my changes</button><button className={link} disabled={reset.isPending} onClick={() => setAsk(false)}>Cancel</button></span>
        : <button className={link} onClick={() => setAsk(true)}>Reset my demo</button>}
      {reset.error && <span role="alert" className="text-rose-700">{reset.error.message}</span>}
    </div>
  );
}
