import type { Anomaly } from "../api/types";
import { overlaps } from "./anomaly";

export type Health = "at_risk" | "watch" | "healthy" | "unknown";

/** Campaign health from detected anomalies that overlap the selected period. */
export const HEALTH_RULE = "From statistical anomaly detection in the selected period: At risk = a high-severity anomaly; Watch = medium or low.";

export function healthFromAnomalies(anomalies: Anomaly[] | undefined, campaignId: string, range: { start: string; end: string }):
  { health: Health; reasons: string[]; anomalies: Anomaly[] } {
  if (!anomalies) return { health: "unknown", reasons: [], anomalies: [] };
  const mine = anomalies.filter((a) => a.campaign_id === campaignId && overlaps(a, range));
  const prim = mine.filter((a) => a.is_primary);
  const reasons = (prim.length ? prim : mine).map((a) => `${a.metric_label} (${a.severity})`);
  if (mine.some((a) => a.severity === "high")) return { health: "at_risk", reasons, anomalies: mine };
  if (mine.length) return { health: "watch", reasons, anomalies: mine };
  return { health: "healthy", reasons: [], anomalies: [] };
}
