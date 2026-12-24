import { useQuery } from "@tanstack/react-query";
import { api } from "./client";

export interface ServerStatus { public_demo: boolean; idle_minutes: number; upload: { max_mb: number; max_rows: number; excel: boolean } }

/** How this server is set up: public demo or not, and what it accepts as an upload. */
export const useServerStatus = () => useQuery({ queryKey: ["demo-status"], queryFn: () => api<ServerStatus>("/demo/status"), retry: false, staleTime: Infinity });
export const useUploadLimits = () => useServerStatus().data?.upload ?? { max_mb: 20, max_rows: 100_000, excel: true };
