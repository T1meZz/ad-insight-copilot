import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { anomaly, breakdownRow, DEMO, metricValues, mockApi, overview, renderApp, SYSTEM_ROUTES } from "../test/mockApi";

const timeseries = (u: URL) => u.searchParams.get("start") === "2026-03-04"
  ? { period: { start: "2026-03-04", end: "2026-03-31" }, granularity: "day",
      points: [{ date: "2026-03-04", ...metricValues() }, { date: "2026-03-05", ...metricValues({ spend: 1200 }) }] }
  : { period: { start: "2026-02-04", end: "2026-03-03" }, granularity: "day",
      points: [{ date: "2026-02-04", ...metricValues({ spend: 800 }) }, { date: "2026-02-05", ...metricValues({ spend: 900 }) }] };

const filters = { date_min: "2026-01-01", date_max: "2026-03-31", campaign_id: ["C01", "C03", "C07"], ad_group: [],
  channel: ["Search", "Video"], objective: [], region: ["UK", "US"], device: ["mobile"],
  campaigns: [{ id: "C01", name: "Alpha Search" }, { id: "C03", name: "Beta Feed" }, { id: "C07", name: "Gamma Video" }] };

const ANOMS = [
  anomaly(),
  anomaly({ id: 2, metric: "cpa", metric_label: "CPA", direction: "up", change_pct: 0.52, is_primary: false, related_ids: [1] }),
  anomaly({ id: 3, campaign_id: "C07", campaign_name: "Gamma Video", metric: "ctr", metric_label: "CTR", severity: "medium",
    change_pct: -0.3, incident_key: "C07:2026-03-01", window_start: "2026-03-01", contributions: {} }),
  anomaly({ id: 4, campaign_id: "C01", campaign_name: "Alpha Search", severity: "low", window_start: "2026-01-10", window_end: "2026-01-15", incident_key: "C01:x" }),
];
ANOMS[0].related_ids = [2];
const anomalyList = { run: { run_id: "r1", created_at: "2026-12-18T00:00:00Z", anomaly_count: 4, incident_count: 3, duration_ms: 350, config: {} }, anomalies: ANOMS };

const campaignRows = [
  breakdownRow("C01", "Alpha Search", { spend: 9000, cpa: 19.5 }, { cpa: -0.02 }),
  breakdownRow("C03", "Beta Feed", { spend: 5000, cpa: 34.46 }, { cpa: 0.3, cvr: -0.23 }),
  breakdownRow("C07", "Gamma Video", { spend: 7000, cpa: 95.1 }, { cpa: 0.12 }),
];

function demoRoutes(extra = {}) {
  return {
    ...SYSTEM_ROUTES,
    "GET /datasets": () => [DEMO],
    "GET /metrics/overview": () => overview(metricValues({ cpa: 29.4687, roas: 3.0049 }), metricValues({ cpa: 27.7139 }), { cpa: 0.0633, roas: -0.1096 }),
    "GET /metrics/timeseries": timeseries,
    "GET /metrics/filters": () => filters,
    "GET /anomalies": () => anomalyList,
    "GET /insights": () => null,
    "GET /metrics/breakdown": (u: URL) => ({ period: { start: "2026-03-04", end: "2026-03-31" }, compare_period: null, by: u.searchParams.get("by"),
      rows: u.searchParams.get("by") === "campaign_id" ? campaignRows.filter((r) => !u.searchParams.get("campaign_id") || r.key === u.searchParams.get("campaign_id"))
        : [breakdownRow("mobile", "mobile", { cvr: 0.016 }, { cvr: -0.435 })] }),
    ...extra,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("Overview", () => {
  it("shows the synthetic banner and backend-computed KPI values", async () => {
    mockApi(demoRoutes());
    renderApp("/");
    expect(await screen.findByTestId("synthetic-banner")).toHaveTextContent("SYNTHETIC DATA");
    expect(await screen.findByTestId("kpi-value-cpa")).toHaveTextContent("$29.47");
    expect(screen.getByTestId("kpi-value-roas")).toHaveTextContent("3.00x");
    expect(screen.getAllByLabelText(/\+6\.3% vs previous period, bad/).length).toBeGreaterThan(0);
  });

  it("requests the default 28-day window anchored to the data end", async () => {
    const { calls } = mockApi(demoRoutes());
    renderApp("/");
    await screen.findByTestId("kpi-value-cpa");
    const ov = calls.find((c) => c.path === "/metrics/overview")!;
    expect(ov.url.searchParams.get("start")).toBe("2026-03-04");
    expect(ov.url.searchParams.get("end")).toBe("2026-03-31");
  });

  it("changing the preset re-queries with a new range", async () => {
    const { calls } = mockApi(demoRoutes());
    renderApp("/");
    await screen.findByTestId("kpi-value-cpa");
    fireEvent.click(screen.getByRole("button", { name: "7D" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/metrics/overview" && c.url.searchParams.get("start") === "2026-03-25")).toBe(true));
  });

  it("lists primary anomalies overlapping the selected period", async () => {
    mockApi(demoRoutes());
    renderApp("/");
    const card = await screen.findByTestId("top-anomalies");
    await within(card).findByText("CVR fell 34.7% vs baseline");
    expect(within(card).getByText("CTR fell 30.0% vs baseline")).toBeInTheDocument();
    expect(within(card).queryByText(/CPA rose/)).not.toBeInTheDocument(); // related, not primary
    expect(within(card).queryByText(/Alpha Search/)).not.toBeInTheDocument(); // outside the period
    expect(within(card).getAllByRole("link")[0]).toHaveAttribute("href", "/insights?anomaly=1");
  });

  it("says 'no prior data' instead of showing zeros when there is no comparison", async () => {
    mockApi(demoRoutes({ "GET /metrics/overview": () => overview(metricValues(), null) }));
    renderApp("/");
    expect((await screen.findAllByText("No prior data to compare")).length).toBe(11);
  });

  it("trend chart can switch to an accessible table view", async () => {
    mockApi(demoRoutes());
    renderApp("/");
    fireEvent.click(await screen.findByRole("button", { name: "View as table" }));
    const table = await screen.findByTestId("trend-table");
    const row = within(table).getByText("2026-03-05").closest("tr")!;
    expect(row).toHaveTextContent("$1,200");
    expect(row).toHaveTextContent("2026-02-05"); // aligned previous-period date
    expect(row).toHaveTextContent("$900");
  });

  it("shows an empty state and loads the demo dataset", async () => {
    let datasets: unknown[] = [];
    const { calls } = mockApi({ ...demoRoutes(), "GET /datasets": () => datasets,
      "POST /datasets/demo": () => { datasets = [DEMO]; return { dataset: DEMO, created: true }; } });
    renderApp("/");
    fireEvent.click(await screen.findByRole("button", { name: /Load Demo Dataset/ }));
    expect(await screen.findByTestId("synthetic-banner")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST" && c.path === "/datasets/demo")).toBe(true);
  });

  it("does not show the synthetic banner for uploaded data", async () => {
    mockApi(demoRoutes({ "GET /datasets": () => [{ ...DEMO, id: 2, is_synthetic: false, source_type: "upload", name: "mine" }] }));
    renderApp("/");
    await screen.findByTestId("kpi-value-cpa");
    expect(screen.queryByTestId("synthetic-banner")).not.toBeInTheDocument();
    expect(screen.getByText("Uploaded")).toBeInTheDocument();
  });
});

describe("Campaign Analytics", () => {
  it("health column comes from anomalies in the selected period", async () => {
    mockApi(demoRoutes());
    renderApp("/campaigns");
    const table = await screen.findByTestId("campaign-table");
    await within(table).findByText("At risk");
    const row = (name: string) => within(table).getByText(name).closest("tr")!;
    expect(row("Beta Feed")).toHaveTextContent("At risk");
    expect(row("Gamma Video")).toHaveTextContent("Watch");
    expect(row("Alpha Search")).toHaveTextContent("Healthy"); // its anomaly is in January
  });

  it("sorts by CPA and filters by health and search", async () => {
    mockApi(demoRoutes());
    renderApp("/campaigns");
    const table = await screen.findByTestId("campaign-table");
    await within(table).findByText("Alpha Search");
    const names = () => within(table).getAllByRole("link").map((a) => a.textContent);
    expect(names()).toEqual(["Alpha Search", "Gamma Video", "Beta Feed"]); // spend desc
    fireEvent.click(within(table).getByRole("button", { name: /CPA/ }));
    expect(names()).toEqual(["Gamma Video", "Beta Feed", "Alpha Search"]); // cpa desc
    await within(table).findByText("At risk");
    fireEvent.change(screen.getByLabelText("Health"), { target: { value: "at_risk" } });
    expect(names()).toEqual(["Beta Feed"]);
    fireEvent.change(screen.getByLabelText("Health"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Search campaigns"), { target: { value: "gamma" } });
    expect(names()).toEqual(["Gamma Video"]);
  });

  it("passes dimension filters to the API", async () => {
    const { calls } = mockApi(demoRoutes());
    renderApp("/campaigns");
    await screen.findByTestId("campaign-table");
    fireEvent.change(await screen.findByLabelText("Channel"), { target: { value: "Video" } });
    await waitFor(() => expect(calls.some((c) => c.path === "/metrics/breakdown" && c.url.searchParams.get("channel") === "Video")).toBe(true));
  });

  it("campaign detail scopes requests to the campaign and shows the breakdown", async () => {
    const { calls } = mockApi(demoRoutes());
    renderApp("/campaigns/C03");
    expect(await screen.findByRole("heading", { name: "Beta Feed" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Device" }));
    const table = await screen.findByTestId("breakdown-table");
    await within(table).findByText("mobile");
    expect(calls.filter((c) => c.path === "/metrics/overview").every((c) => c.url.searchParams.get("campaign_id") === "C03")).toBe(true);
    expect(calls.some((c) => c.path === "/metrics/breakdown" && c.url.searchParams.get("by") === "device")).toBe(true);
  });

  it("unknown campaign shows an error", async () => {
    mockApi(demoRoutes());
    renderApp("/campaigns/NOPE");
    expect(await screen.findByText(/is not in this dataset/)).toBeInTheDocument();
  });
});

describe("AI Insights (anomalies)", () => {
  it("lists incidents, selects the first, and shows computed facts and attribution", async () => {
    mockApi(demoRoutes());
    renderApp("/insights");
    expect(await screen.findByTestId("run-summary")).toHaveTextContent("3 incidents · 4 metric anomalies");
    const list = screen.getByRole("list", { name: "Anomalies" });
    expect(within(list).queryByText(/CPA rose/)).not.toBeInTheDocument(); // incidents view hides related metrics
    expect(within(list).getByText("Also: CPA")).toBeInTheDocument();
    const detail = screen.getByTestId("anomaly-detail");
    expect(within(detail).getByRole("heading", { name: "CVR fell 34.7% vs baseline" })).toBeInTheDocument();
    expect(within(detail).getByText("3.22%")).toBeInTheDocument();
    expect(within(detail).getByText("p < 1e-6")).toBeInTheDocument();
    expect(within(detail).getByText("$10,397")).toBeInTheDocument();
    expect(screen.getByTestId("attribution-device")).toHaveTextContent("Concentrated in mobile: explains 84% of the change with 63% of the traffic.");
    expect(screen.getByTestId("attribution-ad_group")).toHaveTextContent("Not concentrated: no single ad group explains 70% or more");
    expect(await within(detail).findByRole("button", { name: /Generate insight/ })).toBeEnabled();
  });

  it("all-metrics view, severity filter, related chips and deep link", async () => {
    mockApi(demoRoutes());
    renderApp("/insights?anomaly=3");
    const detail = await screen.findByTestId("anomaly-detail");
    expect(within(detail).getByRole("heading", { name: "CTR fell 30.0% vs baseline" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "All metrics" }));
    expect(await screen.findByTestId("anomaly-2")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Severity"), { target: { value: "medium" } });
    const list = screen.getByRole("list", { name: "Anomalies" });
    expect(within(list).getAllByRole("button")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Severity"), { target: { value: "" } });
    fireEvent.click(screen.getByTestId("anomaly-1"));
    fireEvent.click(within(screen.getByTestId("anomaly-detail")).getByRole("button", { name: "CPA +52.0%" }));
    expect(await screen.findByRole("heading", { name: "CPA rose 52.0% vs baseline" })).toBeInTheDocument();
  });

  it("re-run detection posts and refetches", async () => {
    const { calls } = mockApi(demoRoutes({ "POST /anomalies/detect": () => anomalyList.run }));
    renderApp("/insights");
    fireEvent.click(await screen.findByRole("button", { name: /Re-run detection/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/anomalies/detect" && c.url.searchParams.get("dataset_id") === "1")).toBe(true));
    await waitFor(() => expect(calls.filter((c) => c.path === "/anomalies" && c.method === "GET").length).toBeGreaterThan(1));
  });

  it("empty state when nothing was detected", async () => {
    mockApi(demoRoutes({ "GET /anomalies": () => ({ run: anomalyList.run, anomalies: [] }) }));
    renderApp("/insights");
    expect(await screen.findByText("No anomalies detected")).toBeInTheDocument();
  });

  it("campaign detail lists its anomalies and links to insights", async () => {
    mockApi(demoRoutes());
    renderApp("/campaigns/C03");
    expect(await screen.findByText("Detected anomalies")).toBeInTheDocument();
    expect(screen.getByTestId("anomaly-1")).toHaveTextContent("CVR fell 34.7% vs baseline");
  });
});
