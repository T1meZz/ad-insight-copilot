import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useDatasets } from "../api/hooks";
import type { Dataset, Scope } from "../api/types";
import { addDays } from "../lib/format";

export type RangePreset = "7d" | "14d" | "28d" | "all" | "custom";
export const PRESETS: { key: Exclude<RangePreset, "custom">; label: string; days: number | null }[] = [
  { key: "7d", label: "7D", days: 7 },
  { key: "14d", label: "14D", days: 14 },
  { key: "28d", label: "28D", days: 28 },
  { key: "all", label: "All", days: null },
];

export interface DimensionFilters { channel?: string; region?: string; device?: string; objective?: string }

interface Ctx {
  datasets: Dataset[];
  isLoading: boolean;
  isError: boolean;
  dataset: Dataset | null;
  setDatasetId: (id: number) => void;
  preset: RangePreset;
  setPreset: (p: RangePreset) => void;
  range: { start: string; end: string } | null;
  setCustomRange: (start: string, end: string) => void;
  filters: DimensionFilters;
  setFilter: (k: keyof DimensionFilters, v: string | undefined) => void;
  clearFilters: () => void;
  /** Scope for metric API calls, or null while no dataset is selected. */
  scope: Scope | null;
}

const DatasetCtx = createContext<Ctx | null>(null);
const LS_KEY = "adinsight.datasetId";

export function computeRange(ds: Dataset, preset: RangePreset, custom: { start: string; end: string } | null) {
  if (preset === "custom" && custom) return custom;
  const p = PRESETS.find((x) => x.key === preset) ?? PRESETS[2];
  if (p.days === null) return { start: ds.date_min, end: ds.date_max };
  const start = addDays(ds.date_max, -(p.days - 1));
  return { start: start < ds.date_min ? ds.date_min : start, end: ds.date_max };
}

export function DatasetProvider({ children }: { children: ReactNode }) {
  const { data, isLoading, isError } = useDatasets();
  const datasets = useMemo(() => data ?? [], [data]);
  const [datasetId, setDatasetIdState] = useState<number | null>(() => {
    const v = Number(localStorage.getItem(LS_KEY));
    return Number.isFinite(v) && v > 0 ? v : null;
  });
  const [preset, setPresetState] = useState<RangePreset>("28d");
  const [custom, setCustom] = useState<{ start: string; end: string } | null>(null);
  const [filters, setFilters] = useState<DimensionFilters>({});

  const dataset = datasets.find((d) => d.id === datasetId) ?? datasets[0] ?? null;

  useEffect(() => {
    if (dataset && dataset.id !== datasetId) setDatasetIdState(dataset.id);
  }, [dataset, datasetId]);

  const setDatasetId = useCallback((id: number) => {
    localStorage.setItem(LS_KEY, String(id));
    setDatasetIdState(id);
    setFilters({});
    setCustom(null);
    setPresetState("28d");
  }, []);

  const setPreset = useCallback((p: RangePreset) => setPresetState(p), []);
  const setCustomRange = useCallback((start: string, end: string) => {
    setCustom(start <= end ? { start, end } : { start: end, end: start });
    setPresetState("custom");
  }, []);
  const setFilter = useCallback((k: keyof DimensionFilters, v: string | undefined) =>
    setFilters((f) => ({ ...f, [k]: v || undefined })), []);
  const clearFilters = useCallback(() => setFilters({}), []);

  const range = dataset ? computeRange(dataset, preset, custom) : null;

  const scope = useMemo<Scope | null>(() => {
    if (!dataset || !range) return null;
    const s: Scope = { dataset_id: dataset.id, start: range.start, end: range.end };
    for (const [k, v] of Object.entries(filters)) if (v) (s as unknown as Record<string, string[]>)[k] = [v];
    return s;
  }, [dataset, range?.start, range?.end, filters]); // eslint-disable-line react-hooks/exhaustive-deps

  const value: Ctx = {
    datasets, isLoading, isError, dataset, setDatasetId, preset, setPreset, range, setCustomRange,
    filters, setFilter, clearFilters, scope,
  };
  return <DatasetCtx.Provider value={value}>{children}</DatasetCtx.Provider>;
}

export function useDatasetContext(): Ctx {
  const ctx = useContext(DatasetCtx);
  if (!ctx) throw new Error("useDatasetContext must be used inside DatasetProvider");
  return ctx;
}
