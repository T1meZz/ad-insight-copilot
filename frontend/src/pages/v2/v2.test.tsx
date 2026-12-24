import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { CampaignDetail, RoundDetail } from "../../api/v2";
import { fmtUnit, stepOf, toneOf } from "../../lib/v2";
import fixtures from "../../test/fixtures/v2.json";
import { mockApi, renderApp, SYSTEM_ROUTES, type Handler } from "../../test/mockApi";

const F = fixtures as unknown as Record<string, unknown>;
const get = (over: Record<string, Handler> = {}) => mockApi({ ...SYSTEM_ROUTES, "GET /datasets": () => [], ...Object.fromEntries(Object.entries(F).map(([k, v]) => [`GET /v2${k}`, () => v])), ...over });
const roundId = (c: number, n: number) => (F[`/campaigns/${c}`] as CampaignDetail).timeline.find((t) => t.round_number === n)!.id;
const pendingId = roundId(2, 0);
const json = (c: { body?: BodyInit | null }) => JSON.parse(String(c.body));
const conflict = (message: string) => new Response(JSON.stringify({ detail: { message } }), { status: 409 });
afterEach(() => vi.unstubAllGlobals());

describe("helpers", () => {
  it("formats units, steps and polarity", () => {
    expect([fmtUnit(0.0123, "ratio"), fmtUnit(12.3, "currency"), fmtUnit(4.111, "multiple"), fmtUnit(null, "count")]).toEqual(["1.23%", "$12.30", "4.11x", "—"]);
    expect([stepOf("DATA_READY"), stepOf("PENDING_APPROVAL"), stepOf("COMPLETED")]).toEqual([1, 3, 7]);
    expect(toneOf(-0.2, "lower")).toContain("emerald"); expect(toneOf(-0.2, "higher")).toContain("rose"); expect(toneOf(0.001, "higher")).toContain("slate");
  });
});

describe("campaign list", () => {
  it("labels simulations and points to work that waits for a person", async () => {
    get(); renderApp("/optimize");
    const t = await screen.findByRole("table", { name: "Campaigns" });
    expect(within(t).getAllByText("Simulation")).toHaveLength(2);
    expect(screen.getByText(/Waiting for you/)).toHaveTextContent("Pending campaign");
  });
  it("offers demos when empty and shows a failed demo", async () => {
    const { calls } = get({ "GET /v2/campaigns": () => [], "POST /v2/demo/ecommerce": () => conflict("A demo is already being prepared.") });
    renderApp("/optimize");
    fireEvent.click(await screen.findByText("E-commerce, five rounds"));
    expect(await screen.findByText("A demo is already being prepared.")).toBeInTheDocument();
    expect(calls.some((c) => c.path === "/v2/demo/ecommerce")).toBe(true);
  });
});

describe("workspace", () => {
  it("shows the next action, incidents and audit log", async () => {
    get(); renderApp("/optimize/2");
    expect(await screen.findByRole("button", { name: "Review strategies" })).toBeInTheDocument();
    expect(await screen.findByText(/Concentrated in device mobile/)).toBeInTheDocument();
    expect(screen.getByText(/No real ad account is connected/)).toBeInTheDocument();
  });
  it("approves a strategy with a comment", async () => {
    const { calls } = get(Object.fromEntries((F[`/rounds/${pendingId}`] as RoundDetail).strategies.map((s) => [`POST /v2/strategies/${s.id}/review`, () => F[`/rounds/${pendingId}`]])));
    renderApp("/optimize/2?tab=strategies");
    fireEvent.change((await screen.findAllByLabelText("Comment"))[0], { target: { value: "Looks right" } });
    fireEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/review"))).toBe(true));
    expect(json(calls.find((c) => c.path.endsWith("/review"))!)).toEqual({ approve: true, comment: "Looks right" });
    expect(screen.getByText("Rule-based, no language model")).toBeInTheDocument();
  });
  it("shows why policy blocked an approval", async () => {
    get(Object.fromEntries((F[`/rounds/${pendingId}`] as RoundDetail).strategies.map((s) => [`POST /v2/strategies/${s.id}/review`, () => conflict("Blocked by policy: Emergency stop")])));
    renderApp("/optimize/2?tab=strategies");
    fireEvent.click((await screen.findAllByRole("button", { name: "Approve" }))[0]);
    expect(await screen.findByText("Blocked by policy: Emergency stop")).toBeInTheDocument();
  });
  it("adds a strategy by hand", async () => {
    const { calls } = get({ [`POST /v2/rounds/${pendingId}/strategies/add`]: () => F[`/rounds/${pendingId}`] });
    renderApp("/optimize/2?tab=strategies");
    fireEvent.click(await screen.findByRole("button", { name: "Add a strategy" }));
    const d = screen.getByRole("dialog");
    fireEvent.change(within(d).getByLabelText("Change"), { target: { value: "budget_change" } });
    fireEvent.change(within(d).getByLabelText(/Size/), { target: { value: "-15" } });
    fireEvent.change(within(d).getByLabelText("Reason"), { target: { value: "Save money" } });
    fireEvent.click(within(d).getByRole("button", { name: "Add strategy" }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/add"))).toBe(true));
    expect(json(calls.find((c) => c.path.endsWith("/add"))!)).toMatchObject({ action_type: "budget_change", target: "campaign", pct: -0.15, from_group: null });
  });
  it.each([["VALIDATED_NEGATIVE", false], ["GUARDRAIL_VIOLATION", false], ["VALIDATED_POSITIVE", true], ["INCONCLUSIVE", true]])("after %s, keeping the change is possible: %s", async (outcome, can) => {
    get({ [`GET /v2/rounds/${pendingId}`]: () => ({ ...(F[`/rounds/${pendingId}`] as object), state: "EVALUATING", outcome }) });
    renderApp("/optimize/2");
    expect(await screen.findByRole("button", { name: "Roll back" })).toBeInTheDocument();
    expect(!!screen.queryByRole("button", { name: "Keep the change" })).toBe(can);
    if (outcome === "INCONCLUSIVE") { fireEvent.click(screen.getByRole("button", { name: "Keep the change" })); expect(await screen.findByRole("dialog", { name: "Keep an unproven change" })).toBeInTheDocument(); }
  });
  it("offers a retry after a failed execution", async () => {
    get({ [`GET /v2/rounds/${pendingId}`]: () => ({ ...(F[`/rounds/${pendingId}`] as object), state: "FAILED", error: "Execution failed: 503" }) });
    renderApp("/optimize/2");
    expect(await screen.findByText("Execution failed: 503")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Prepare retry" })).toBeInTheDocument();
  });
  it("shows a missing campaign as an error", async () => {
    get(); renderApp("/optimize/99");
    expect(await screen.findByRole("alert")).toBeInTheDocument();
  });
});

describe("timeline, causal analysis, experiments, report", () => {
  it("lists all rounds, never sums effects, and compares two rounds", async () => {
    get(); renderApp("/optimize/1?tab=timeline");
    const t = await screen.findByRole("table", { name: "Rounds" });
    expect(within(t).getAllByRole("row")).toHaveLength(7);
    expect(screen.getByText(/They are not added up/)).toBeInTheDocument();
    expect(await screen.findByRole("table", { name: "Round comparison" })).toBeInTheDocument();
  });
  it("separates arithmetic from hypotheses and traces a selected metric", async () => {
    get(); renderApp("/optimize/1?tab=causal&round=1");
    const g = await screen.findByRole("group", { name: "Metric graph" });
    expect(g.querySelectorAll("path[stroke-dasharray]")).toHaveLength(1);
    fireEvent.click(within(g).getByRole("button", { name: /^ROAS/ }));
    expect(within(screen.getByLabelText("Selected metric")).getByText("1000 * ctr * cvr * aov / cpm")).toBeInTheDocument();
    for (const k of ["Observed fact", "Mathematical attribution", "Business hypothesis", "Causally validated effect"]) expect(screen.getAllByText(k).length).toBeGreaterThan(0);
    expect(screen.getByText(/not the hypothesis about the cause/)).toBeInTheDocument();
  });
  it("shows the estimate next to labelled simulation truth", async () => {
    get(); renderApp("/optimize/1?tab=experiments&round=3");
    expect(await screen.findByText("Simulation ground truth")).toBeInTheDocument();
    expect(screen.getAllByText("Difference-in-differences").length).toBeGreaterThan(0);
    expect(screen.getByText("Trends before the test")).toBeInTheDocument();
  });
  it("renders the report with export links", async () => {
    get(); renderApp("/optimize/1?tab=report");
    expect(await screen.findByText(/All data comes from the Mock DSP/)).toBeInTheDocument();
    expect(screen.getByText("Markdown").closest("a")).toHaveAttribute("href", "/api/v2/campaigns/1/report?kind=executive&format=md");
  });
});

describe("learning, integration, business, benchmark", () => {
  it("shows results that are kept but not counted", async () => {
    get(); renderApp("/learning");
    const t = await screen.findByRole("table", { name: "Strategy memory" });
    const inconclusive = within(t).getAllByRole("row").find((r) => within(r).queryByText("Inconclusive"))!;
    expect(within(inconclusive).getByText("No")).toBeInTheDocument();
  });
  it("marks real platforms as planned and can stop execution", async () => {
    const { calls } = get({ "PUT /v2/governance": () => F["/governance"] });
    renderApp("/dsp");
    const t = await screen.findByRole("table", { name: "Platforms" });
    await waitFor(() => expect(within(t).getAllByText("Planned")).toHaveLength(5));
    fireEvent.click(await screen.findByRole("button", { name: "Stop all execution" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PUT")).toBe(true));
    expect(json(calls.find((c) => c.method === "PUT")!).config).toMatchObject({ emergency_stop: true, max_change_per_action: 0.3 });
  });
  it("saves an edited profile and shows validation errors", async () => {
    const { calls } = get({ "POST /v2/profiles": () => new Response(JSON.stringify({ detail: { message: "The profile is not valid.", errors: ["Circular metric dependency: ctr -> ctr"] } }), { status: 422 }) });
    renderApp("/business");
    fireEvent.change(await screen.findByLabelText("Drivers of CTR"), { target: { value: "ctr / 2" } });
    fireEvent.click(screen.getByRole("button", { name: "Save version 2" }));
    expect(await screen.findByText(/Circular metric dependency/)).toBeInTheDocument();
    expect(json(calls.find((c) => c.method === "POST")!).metrics.find((m: { metric_id: string }) => m.metric_id === "ctr").decomposition).toBe("ctr / 2");
  });
  it("imports only after the mapping is confirmed", async () => {
    const { calls } = get({
      "POST /v2/mapping/preview": () => ({ columns: ["Day", "Impr", "Cost"], rows: 3, sample: [{ Day: "2026-01-01", Impr: "10", Cost: "1" }], suggested: { date: "Day", impressions: "Impr", spend: "Cost" }, targets: ["date", "impressions", "clicks", "spend"], problems: [] }),
      "POST /v2/mapping/import": () => ({ campaign_id: 9, report: { rows_total: 3, rows_loaded: 2, issues: [{ code: "invalid_date", count: 1, message: "Unreadable date", dropped: true }], date_min: "2026-01-01", date_max: "2026-01-02" } }),
    });
    renderApp("/business?tab=import");
    fireEvent.change(await screen.findByLabelText("Select file"), { target: { files: [new File(["x"], "data.csv")] } });
    const go = await screen.findByRole("button", { name: "Import data" });
    expect(go).toBeDisabled();
    fireEvent.click(screen.getByLabelText("The mapping and definitions are correct"));
    fireEvent.click(go);
    expect(await screen.findByText(/2 of 3 rows imported/)).toBeInTheDocument();
    expect(screen.getByText(/Unreadable date: 1 row, removed/)).toBeInTheDocument();
    expect((calls.find((c) => c.path.endsWith("/import"))!.body as FormData).get("confirmed")).toBe("true");
  });
 it("analyzes an imported file in one click and names the server's limits", async () => {
    const { calls } = get({
      "GET /demo/status": () => ({ public_demo: true, idle_minutes: 60, upload: { max_mb: 2, max_rows: 20000, excel: false } }),
      "POST /v2/mapping/preview": () => ({ columns: ["Day"], rows: 3, sample: [{ Day: "2026-01-01" }], suggested: { date: "Day" }, targets: ["date"], problems: [] }),
      "POST /v2/mapping/import": () => ({ campaign_id: 2, report: { rows_total: 3, rows_loaded: 3, issues: [], date_min: "2026-01-01", date_max: "2026-01-02" } }),
      "POST /v2/campaigns/2/rounds": () => ({ id: 77 }), "POST /v2/rounds/77/analyze": () => ({}),
    });
    renderApp("/business?tab=import");
    expect(await screen.findByText("CSV or JSON, up to 2 MB and 20,000 rows.")).toBeInTheDocument();
    expect(screen.getByLabelText("Select file")).toHaveAttribute("accept", ".csv,.json");
    fireEvent.change(screen.getByLabelText("Select file"), { target: { files: [new File(["x"], "data.csv")] } });
    fireEvent.click(await screen.findByLabelText("The mapping and definitions are correct"));
    fireEvent.click(screen.getByRole("button", { name: "Import data" }));
    fireEvent.click(await screen.findByRole("button", { name: "Analyze now" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Pending campaign" })).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST").map((c) => c.path).slice(-2)).toEqual(["/v2/campaigns/2/rounds", "/v2/rounds/77/analyze"]);
  });
  it("never shows scores for systems that were not run", async () => {
    get(); renderApp("/benchmark");
    const t = await screen.findByRole("table", { name: "Diagnosis benchmark" });
    expect(within(t).getAllByText("Not evaluated")).toHaveLength(2);
    const cells = within(within(t).getAllByRole("row")[2]).getAllByRole("cell");
    expect(cells[1]).toHaveTextContent(/^$/); expect(cells[2]).toHaveTextContent(/^$/);
    expect(screen.getByText(/do not predict accuracy on real accounts/)).toBeInTheDocument();
    expect(screen.getByText(/a KPI benefit is not proven/)).toBeInTheDocument();
  });
});
