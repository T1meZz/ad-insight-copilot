import { describe, expect, it } from "vitest";
import type { Dataset } from "../api/types";
import { computeRange } from "../context/DatasetContext";
import { addDays, changeTone, formatChange, formatMetric } from "./format";
import { healthFromAnomalies } from "./health";
import { headline } from "./anomaly";
import { anomaly } from "../test/mockApi";

describe("formatMetric", () => {
  it.each([
    ["spend", 606318.07, true, "$606.3K"],
    ["spend", 4793.2, true, "$4.8K"],
    ["spend", 812.4, true, "$812"],
    ["cpa", 29.4687, false, "$29.47"],
    ["ctr", 0.010279, false, "1.03%"],
    ["roas", 3.0049, false, "3.00x"],
    ["impressions", 54309307, true, "54.3M"],
    ["conversions", 1405, true, "1,405"],
  ] as const)("%s %s -> %s", (k, v, compact, out) => {
    expect(formatMetric(k, v, { compact })).toBe(out);
  });
  it("renders unknown as an em dash", () => {
    expect(formatMetric("cpa", null)).toBe("—");
    expect(formatMetric("roas", undefined)).toBe("—");
  });
});

describe("formatChange / changeTone", () => {
  it("formats signs", () => {
    expect(formatChange(0.0528)).toBe("+5.3%");
    expect(formatChange(-0.4)).toBe("-40.0%");
    expect(formatChange(1.6)).toBe("+160%");
    expect(formatChange(-0.0001)).toBe("0.0%");
    expect(formatChange(null)).toBe("—");
  });
  it("uses metric polarity", () => {
    expect(changeTone("cpa", 0.3)).toBe("bad");
    expect(changeTone("cpa", -0.3)).toBe("good");
    expect(changeTone("roas", -0.2)).toBe("bad");
    expect(changeTone("ctr", 0.005)).toBe("neutral"); // < 1% move
    expect(changeTone("spend", 0.5)).toBe("neutral"); // spend has no inherent direction
  });
});

describe("healthFromAnomalies", () => {
  const range = { start: "2026-03-04", end: "2026-03-31" };
  it("high-severity anomaly in range -> at risk", () => {
    const h = healthFromAnomalies([anomaly()], "C03", range);
    expect(h.health).toBe("at_risk");
    expect(h.reasons).toEqual(["CVR (high)"]);
  });
  it("medium/low -> watch", () => expect(healthFromAnomalies([anomaly({ severity: "low" })], "C03", range).health).toBe("watch"));
  it("anomaly outside range is ignored", () =>
    expect(healthFromAnomalies([anomaly({ window_start: "2026-01-05", window_end: "2026-01-09" })], "C03", range).health).toBe("healthy"));
  it("other campaigns don't count", () => expect(healthFromAnomalies([anomaly()], "C01", range).health).toBe("healthy"));
  it("unknown while loading", () => expect(healthFromAnomalies(undefined, "C03", range).health).toBe("unknown"));
});

describe("anomaly headline", () => {
  it("is built only from computed fields", () => {
    expect(headline(anomaly())).toBe("CVR fell 34.7% vs baseline");
    expect(headline(anomaly({ metric: "cpa", metric_label: "CPA", direction: "up", change_pct: 0.52 }))).toBe("CPA rose 52.0% vs baseline");
    expect(headline(anomaly({ anomaly_type: "zero_conversion", metric: "conversions", days: 3, baseline_value: 255.8 }))).toBe("No conversions recorded for 3 days (≈256 expected)");
    expect(headline(anomaly({ anomaly_type: "overpacing", metric: "spend", change_pct: 1.683 }))).toBe("Daily spend +168% above its 14-day median");
  });
});

describe("computeRange", () => {
  const ds = { date_min: "2026-01-01", date_max: "2026-03-31" } as Dataset;
  it("anchors presets to the end of the data", () => {
    expect(computeRange(ds, "28d", null)).toEqual({ start: "2026-03-04", end: "2026-03-31" });
    expect(computeRange(ds, "7d", null)).toEqual({ start: "2026-03-25", end: "2026-03-31" });
    expect(computeRange(ds, "all", null)).toEqual({ start: "2026-01-01", end: "2026-03-31" });
  });
  it("clamps to the dataset start", () => {
    expect(computeRange({ date_min: "2026-03-20", date_max: "2026-03-31" } as Dataset, "28d", null).start).toBe("2026-03-20");
  });
  it("uses custom range", () => {
    expect(computeRange(ds, "custom", { start: "2026-02-01", end: "2026-02-10" })).toEqual({ start: "2026-02-01", end: "2026-02-10" });
  });
  it("addDays crosses months", () => expect(addDays("2026-03-01", -1)).toBe("2026-02-28"));
});
