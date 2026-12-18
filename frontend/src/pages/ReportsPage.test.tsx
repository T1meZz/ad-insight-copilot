import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AIItemOut, ReportBundle } from "../api/types";
import { DEMO, mockApi, renderApp, SYSTEM_ROUTES } from "../test/mockApi";
import { brandOf } from "./ReportsPage";

const sec = (id: number, status: AIItemOut["status"] = "draft", over: Partial<AIItemOut> = {}): AIItemOut => ({
  id, item_type: "insight", status, text: `Section ${id} text with $109,992.`, original_text: "", edited: false, evidence: ["F1"],
  validation: { passed: true }, priority_score: null, impact: null, confidence: null, effort: null, category: null,
  created_at: "", updated_at: "", ...over,
});

function report(approved: number, status: "draft" | "final" = "draft", over: Partial<ReportBundle> = {}): ReportBundle {
  const keys = ["executive_summary", "highlights", "issues", "next_steps"];
  const ai = keys.map((k, i) => ({ key: k, title: k, kind: "ai" as const, item: sec(100 + i, i < approved ? "approved" : "draft") }));
  return {
    id: 7, title: "Campaign Performance Report — Lumelle Skincare", client_name: "Lumelle Skincare", dataset_id: 1, campaign_ids: ["C03", "C04"],
    period: { start: "2026-03-04", end: "2026-03-31" }, compare_period: { start: "2026-02-04", end: "2026-03-03" }, tone: "executive",
    status, version: 1, created_at: "", finalized_at: status === "final" ? "2026-12-18T00:00:00Z" : null, is_synthetic: true,
    meta: { provider: "mock", model: "mock-template-v1", is_mock: true, prompt: "report_narrative.v1", attempts: [{ ok: true }] },
    readiness: { approved, total: 4, ready: approved === 4, blocked_by_validation: 0 },
    sections: [ai[0], { key: "key_metrics", title: "Key Metrics", kind: "data", markdown: "| Metric | This period |\n|---|---:|\n| Spend | $109,992 |" },
      ai[1], ai[2], ai[3]],
    facts: [{ id: "F1", key: "spend.value", label: "Spend, report period", value: 109992, unit: "currency", group: "metric", display: "$109,992" }],
    anomaly_count: 1, approved_recommendation_count: 0, ...over,
  };
}

const filters = { date_min: "2026-01-01", date_max: "2026-03-31", campaign_id: [], ad_group: [], channel: [], objective: [], region: [], device: [],
  campaigns: [{ id: "C03", name: "Lumelle Skincare - Serum Launch Feed" }, { id: "C04", name: "Lumelle Skincare - Brand Video" }, { id: "C01", name: "Fernbrook Outdoor - Spring Gear Search" }] };

function routes(extra = {}) {
  return { ...SYSTEM_ROUTES, "GET /datasets": () => [DEMO], "GET /metrics/filters": () => filters, "GET /reports": () => [], ...extra };
}

afterEach(() => vi.unstubAllGlobals());

describe("Report Generator", () => {
  it("brand helper", () => {
    expect(brandOf("Lumelle Skincare - Brand Video")).toBe("Lumelle Skincare");
    expect(brandOf("Standalone")).toBe("Standalone");
  });

  it("selecting a brand picks its campaigns, fills the client and posts the report request", async () => {
    const { calls } = mockApi(routes({ "POST /reports": () => report(0), "GET /reports/7": () => report(0) }));
    renderApp("/reports");
    fireEvent.click(await screen.findByLabelText("Brand Lumelle Skincare"));
    expect(screen.getByLabelText("Client name")).toHaveValue("Lumelle Skincare");
    fireEvent.click(screen.getByRole("button", { name: "Detailed" }));
    fireEvent.click(screen.getByRole("button", { name: /Generate report/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/reports")).toBe(true));
    const body = JSON.parse(String(calls.find((c) => c.method === "POST" && c.path === "/reports")!.body));
    expect(body).toEqual({ dataset_id: 1, client_name: "Lumelle Skincare", campaign_ids: ["C03", "C04"], start: "2026-03-04", end: "2026-03-31", tone: "detailed" });
    expect(await screen.findByTestId("readiness")).toHaveTextContent("0/4 AI-written sections approved");
  });

  it("finalize is locked until every AI section is approved; draft exports are labelled", async () => {
    mockApi(routes({ "GET /reports/7": () => report(3) }));
    renderApp("/reports?report=7");
    expect(await screen.findByTestId("readiness")).toHaveTextContent("3/4");
    expect(screen.getByRole("button", { name: /Finalize/ })).toBeDisabled();
    expect(screen.getByRole("link", { name: /Download draft \.md/ })).toHaveAttribute("href", "/api/reports/7/export?format=md");
    expect(screen.getByRole("link", { name: /Printable HTML/ })).toHaveAttribute("href", "/api/reports/7/export?format=html&inline=true");
    expect(screen.getByText(/no recommendations are approved yet/)).toBeInTheDocument();
  });

  it("finalizes when ready and shows the final state", async () => {
    let state = report(4);
    const { calls } = mockApi(routes({ "GET /reports/7": () => state, "POST /reports/7/finalize": () => (state = report(4, "final")) }));
    renderApp("/reports?report=7");
    const fin = await screen.findByRole("button", { name: /Finalize/ });
    expect(fin).toBeEnabled();
    fireEvent.click(fin);
    await waitFor(() => expect(calls.some((c) => c.path === "/reports/7/finalize")).toBe(true));
    expect(await screen.findByRole("link", { name: "Download .md" })).toBeInTheDocument();
  });

  it("renders data sections as tables and AI sections with review controls", async () => {
    const { calls } = mockApi(routes({ "GET /reports/7": () => report(0), "PATCH /ai-items/100": () => report(1) }));
    renderApp("/reports?report=7");
    const km = await screen.findByTestId("section-key_metrics");
    expect(within(km).getByRole("table")).toHaveTextContent("$109,992");
    expect(within(km).getByText("Computed from data")).toBeInTheDocument();
    const es = screen.getByTestId("section-executive_summary");
    expect(within(es).getByText("Mock LLM draft")).toBeInTheDocument();
    fireEvent.click(within(es).getByRole("button", { name: /Approve/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && c.path === "/ai-items/100")).toBe(true));
    expect(await screen.findByTestId("readiness")).toHaveTextContent("1/4");
  });

  it("generation errors are shown", async () => {
    mockApi(routes({ "POST /reports": () => new Response(JSON.stringify({ detail: "No data for the selected campaigns and period." }), { status: 422 }) }));
    renderApp("/reports");
    fireEvent.change(await screen.findByLabelText("Client name"), { target: { value: "X" } });
    fireEvent.click(screen.getByRole("button", { name: /Generate report/ }));
    expect(await screen.findByText("No data for the selected campaigns and period.")).toBeInTheDocument();
  });
});
