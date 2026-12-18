import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./client";
import type { EvalRunDetail, EvalRunOut, InsightBundle, InsightStatusMap, ReportBundle, ReportListItem, KBDoc, KBDocDetail, KBDocType, KBSearchResult, KBStatus, ReviewEvent } from "./types";
import type { AnomalyList, Breakdown, Dataset, DetectionRun, Dimension, Filters, MetricDefinition, Overview, Preview, Scope, Timeseries } from "./types";

export function toQuery(params: object): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v === undefined || v === null || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => q.append(k, String(x)));
    else q.append(k, String(v));
  }
  return q.toString();
}

export const useDatasets = () => useQuery({ queryKey: ["datasets"], queryFn: () => api<Dataset[]>("/datasets") });

export const useDefinitions = () =>
  useQuery({ queryKey: ["definitions"], queryFn: () => api<MetricDefinition[]>("/metrics/definitions"), staleTime: Infinity });

export const useFilters = (datasetId: number | null) =>
  useQuery({
    queryKey: ["filters", datasetId],
    queryFn: () => api<Filters>(`/metrics/filters?dataset_id=${datasetId}`),
    enabled: datasetId != null,
  });

export const useOverview = (scope: Scope | null) =>
  useQuery({
    queryKey: ["overview", scope],
    queryFn: () => api<Overview>(`/metrics/overview?${toQuery(scope!)}`),
    enabled: scope != null,
    placeholderData: (prev) => prev,
  });

export const useTimeseries = (scope: Scope | null, granularity: "day" | "week" = "day") =>
  useQuery({
    queryKey: ["timeseries", scope, granularity],
    queryFn: () => api<Timeseries>(`/metrics/timeseries?${toQuery({ ...scope!, granularity })}`),
    enabled: scope != null,
    placeholderData: (prev) => prev,
  });

export const useBreakdown = (scope: Scope | null, by: Dimension) =>
  useQuery({
    queryKey: ["breakdown", scope, by],
    queryFn: () => api<Breakdown>(`/metrics/breakdown?${toQuery({ ...scope!, by })}`),
    enabled: scope != null,
    placeholderData: (prev) => prev,
  });

export function useLoadDemo() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<{ dataset: Dataset; created: boolean }>("/datasets/demo", { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["datasets"] }),
  });
}

export function usePreview() {
  return useMutation({
    mutationFn: (file: File) => {
      const fd = new FormData();
      fd.append("file", file);
      return api<Preview>("/datasets/preview", { method: "POST", body: fd });
    },
  });
}

export function useUpload() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, mapping, name }: { file: File; mapping: Record<string, string | null>; name?: string }) => {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("mapping", JSON.stringify(mapping));
      if (name) fd.append("name", name);
      return api<Dataset>("/datasets/upload", { method: "POST", body: fd });
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["datasets"] }),
  });
}

export function useDeleteDataset() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => fetch(`/api/datasets/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["datasets"] }),
  });
}

export const useAnomalies = (datasetId: number | null) =>
  useQuery({
    queryKey: ["anomalies", datasetId],
    queryFn: () => api<AnomalyList>(`/anomalies?dataset_id=${datasetId}`),
    enabled: datasetId != null,
  });

export function useRunDetection() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (datasetId: number) => api<DetectionRun>(`/anomalies/detect?dataset_id=${datasetId}`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["anomalies"] }),
  });
}

export const useKbStatus = () => useQuery({ queryKey: ["kb-status"], queryFn: () => api<KBStatus>("/kb/status") });
export const useKbDocs = () => useQuery({ queryKey: ["kb-docs"], queryFn: () => api<KBDoc[]>("/kb/documents") });
export const useKbDoc = (id: number | null) =>
  useQuery({ queryKey: ["kb-doc", id], queryFn: () => api<KBDocDetail>(`/kb/documents/${id}`), enabled: id != null });

export const useKbSearch = (query: string, docTypes: KBDocType[]) =>
  useQuery({
    queryKey: ["kb-search", query, docTypes],
    queryFn: () => api<KBSearchResult>("/kb/search", {
      method: "POST", body: JSON.stringify({ query, k: 8, doc_types: docTypes.length ? docTypes : null }),
    }),
    enabled: query.trim().length > 0,
    placeholderData: (prev) => prev,
  });

export function useUploadKbDoc() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ file, title, docType, isFictional }: { file: File; title?: string; docType: KBDocType; isFictional: boolean }) => {
      const fd = new FormData();
      fd.append("file", file);
      if (title) fd.append("title", title);
      fd.append("doc_type", docType);
      fd.append("is_fictional", String(isFictional));
      return api<KBDoc>("/kb/documents", { method: "POST", body: fd });
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["kb-docs"] }); qc.invalidateQueries({ queryKey: ["kb-status"] }); qc.invalidateQueries({ queryKey: ["kb-search"] }); },
  });
}

export function useDeleteKbDoc() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const r = await fetch(`/api/kb/documents/${id}`, { method: "DELETE" });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? "Delete failed");
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["kb-docs"] }); qc.invalidateQueries({ queryKey: ["kb-status"] }); qc.invalidateQueries({ queryKey: ["kb-search"] }); },
  });
}

export const useInsight = (anomalyId: number | null) =>
  useQuery({
    queryKey: ["insight", anomalyId],
    queryFn: () => api<InsightBundle | null>(`/insights?anomaly_id=${anomalyId}`),
    enabled: anomalyId != null,
  });

export const useInsightStatus = (datasetId: number | null) =>
  useQuery({
    queryKey: ["insight-status", datasetId],
    queryFn: () => api<InsightStatusMap>(`/insights/status?dataset_id=${datasetId}`),
    enabled: datasetId != null,
  });

export function useGenerateInsight(anomalyId: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => api<InsightBundle>("/insights/generate", { method: "POST", body: JSON.stringify({ anomaly_id: anomalyId }) }),
    onSuccess: (b) => {
      qc.setQueryData(["insight", anomalyId], b);
      qc.invalidateQueries({ queryKey: ["insight"] });
      qc.invalidateQueries({ queryKey: ["insight-status"] });
    },
  });
}

export interface ReviewBody { action: "approve" | "reject" | "edit" | "reopen" | "rescore"; text?: string; comment?: string; confidence?: number; effort?: number }

export type ReviewTarget = { type: "insight"; anomalyId: number } | { type: "report"; reportId: number };

/** PATCH an AI item; the response is the parent bundle (insight or report), written straight into the cache. */
export function useReviewItem(target: ReviewTarget) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, body }: { id: number; body: ReviewBody }) =>
      api<InsightBundle | ReportBundle>(`/ai-items/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: (b, vars) => {
      if (target.type === "insight") {
        qc.setQueryData(["insight", target.anomalyId], b);
        qc.invalidateQueries({ queryKey: ["insight-status"] });
      } else {
        qc.setQueryData(["report", target.reportId], b);
        qc.invalidateQueries({ queryKey: ["reports"] });
      }
      qc.invalidateQueries({ queryKey: ["item-history", vars.id] });
    },
  });
}

export const useItemHistory = (id: number, enabled: boolean) =>
  useQuery({ queryKey: ["item-history", id], queryFn: () => api<ReviewEvent[]>(`/ai-items/${id}/history`), enabled });

export const useReports = (datasetId: number | null) =>
  useQuery({ queryKey: ["reports", datasetId], queryFn: () => api<ReportListItem[]>(`/reports?dataset_id=${datasetId}`), enabled: datasetId != null });

export const useReport = (id: number | null) =>
  useQuery({ queryKey: ["report", id], queryFn: () => api<ReportBundle>(`/reports/${id}`), enabled: id != null });

export interface CreateReportBody {
  dataset_id: number; client_name: string; campaign_ids: string[]; start: string; end: string; tone: "executive" | "detailed";
}

export function useCreateReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: CreateReportBody) => api<ReportBundle>("/reports", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: (b) => { qc.setQueryData(["report", b.id], b); qc.invalidateQueries({ queryKey: ["reports"] }); },
  });
}

export function useReportAction(id: number) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (action: "regenerate" | "finalize") => api<ReportBundle>(`/reports/${id}/${action}`, { method: "POST" }),
    onSuccess: (b) => { qc.setQueryData(["report", id], b); qc.invalidateQueries({ queryKey: ["reports"] }); },
  });
}

export function useDeleteReport() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const r = await fetch(`/api/reports/${id}`, { method: "DELETE" });
      if (!r.ok) throw new Error("Delete failed");
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["reports"] }),
  });
}

export const useEvalRuns = () =>
  useQuery({
    queryKey: ["eval-runs"],
    queryFn: () => api<EvalRunOut[]>("/eval/runs"),
    refetchInterval: (q) => ((q.state.data ?? []).some((r) => r.status === "running") ? 1000 : false),
  });

/** Keyed on status so the case list is refetched once a run finishes. */
export const useEvalRun = (id: number | null, status: string | undefined) =>
  useQuery({ queryKey: ["eval-run", id, status], queryFn: () => api<EvalRunDetail>(`/eval/runs/${id}`), enabled: id != null });

export function useStartEval() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (datasetId: number) => api<EvalRunOut>("/eval/runs", { method: "POST", body: JSON.stringify({ dataset_id: datasetId }) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["eval-runs"] }),
  });
}

export function useDeleteEval() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: number) => {
      const r = await fetch(`/api/eval/runs/${id}`, { method: "DELETE" });
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? "Delete failed");
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["eval-runs"] }),
  });
}
