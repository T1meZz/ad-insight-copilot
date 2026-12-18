import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { AIItemOut, InsightBundle } from "../../api/types";
import { anomaly, DEMO, mockApi, renderApp, SYSTEM_ROUTES } from "../../test/mockApi";

const item = (over: Partial<AIItemOut>): AIItemOut => ({
  id: 1, item_type: "recommendation", status: "draft", text: "**Do it** — target", original_text: "**Do it** — target",
  edited: false, evidence: ["F1", "K1"], validation: { passed: true }, priority_score: 6931.65, impact: 10397.48,
  confidence: 2, effort: 1, category: "targeting", created_at: "2026-12-18T00:00:00Z", updated_at: "2026-12-18T00:00:00Z", ...over,
});

function bundle(over: Partial<InsightBundle> = {}): InsightBundle {
  return {
    anomaly_id: 1,
    insight: { ...item({ id: 10, item_type: "insight", text: "CVR changed by -34.7% (from 3.22% to 2.10%).\n\n**1. Site problem on mobile** (high confidence) — details.", evidence: ["F1", "K1", "K9"], priority_score: null }), output: {} },
    recommendations: [
      item({ id: 11, text: "**Temporarily shift budget away from mobile** — Feed", priority_score: 6931.65 }),
      item({ id: 12, text: "**Test and fix the journey** — Checkout", priority_score: 5198.74, confidence: 3, effort: 2, category: "landing_page",
        validation: { passed: false, issues: [{ where: "recommendation 2", number: "$4,321", context: "save $4,321" }], unknown_references: [] } }),
    ],
    facts: [{ id: "F1", key: "cvr.change", label: "CVR change, window vs baseline", value: -0.347, unit: "pct_change", group: "metric", display: "-34.7%" }],
    kb_sources: [{ id: "K1", chunk_id: "kb1_0", document_id: 16, title: "Playbook — Conversion-rate drops after the click", doc_type: "strategy", section: "Symptoms", is_fictional: false, text: "x", score: 0.61 }],
    meta: { provider: "mock", model: "mock-template-v1", served_by: "mock-template-v1", is_mock: true, prompt: "anomaly_insight.v1",
      attempts: [{ llm_call_id: 1, ok: true, error: null, latency_ms: 2 }], latency_ms: 2, kb_query: "CVR conversion rate decreased", kb_error: null },
    impact: { value: 10397.48, basis: "excess_spend", formula: "Priority = ..." },
    ...over,
  };
}

function routes(extra = {}) {
  return {
    ...SYSTEM_ROUTES,
    "GET /datasets": () => [DEMO],
    "GET /anomalies": () => ({ run: { run_id: "r", created_at: "", anomaly_count: 1, incident_count: 1, duration_ms: 1, config: {} }, anomalies: [anomaly()] }),
    "GET /metrics/timeseries": () => ({ period: { start: "a", end: "b" }, granularity: "day", points: [] }),
    ...extra,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("Insight panel", () => {
  it("offers generation when no insight exists and posts the anomaly id", async () => {
    let current: InsightBundle | null = null;
    const { calls } = mockApi(routes({ "GET /insights": () => current, "POST /insights/generate": () => (current = bundle()) }));
    renderApp("/insights?anomaly=1");
    fireEvent.click(await screen.findByRole("button", { name: /Generate insight/ }));
    expect(await screen.findByTestId("insight-text")).toHaveTextContent("CVR changed by -34.7%");
    const post = calls.find((c) => c.method === "POST" && c.path === "/insights/generate")!;
    expect(JSON.parse(String(post.body))).toEqual({ anomaly_id: 1 });
    expect(screen.getByRole("button", { name: /Regenerate/ })).toBeInTheDocument();
  });

  it("labels mock output, shows verification, resolves evidence and flags unknown ids", async () => {
    mockApi(routes({ "GET /insights": () => bundle() }));
    renderApp("/insights?anomaly=1");
    const panel = await screen.findByTestId("insight-panel");
    expect(await within(panel).findByText(/Mock LLM — template output, not model-generated/)).toBeInTheDocument();
    expect(within(panel).getByText("All numbers verified against facts")).toBeInTheDocument();
    expect(within(panel).getAllByTitle("CVR change, window vs baseline: -34.7%").length).toBeGreaterThan(0);
    expect(within(panel).getAllByRole("link", { name: /Conversion-rate drops after the click/ })[0]).toHaveAttribute("href", "/knowledge?doc=16");
    expect(within(panel).getByTitle("Not found in the inputs")).toHaveTextContent("K9?");
  });

  it("ranks recommendations, blocks approval of invalid ones, and approves valid ones", async () => {
    const { calls } = mockApi(routes({ "GET /insights": () => bundle(), "PATCH /ai-items/11": () => bundle() }));
    renderApp("/insights?anomaly=1");
    const recs = await screen.findByRole("list", { name: "Recommendations" });
    const items = within(recs).getAllByRole("listitem");
    expect(items[0]).toHaveTextContent("Temporarily shift budget away from mobile");
    expect(items[0]).toHaveTextContent("Priority $6.9K");
    expect(items[1]).toHaveTextContent("Validation failed — approval blocked");
    expect(items[1]).toHaveTextContent("“$4,321”");
    expect(within(items[1]).getByRole("button", { name: /Approve/ })).toBeDisabled();
    fireEvent.click(within(items[0]).getByRole("button", { name: /Approve/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH" && c.path === "/ai-items/11")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.path === "/ai-items/11")!.body))).toEqual({ action: "approve" });
  });

  it("edits text and rescoring sends the new effort", async () => {
    const { calls } = mockApi(routes({ "GET /insights": () => bundle(), "PATCH /ai-items/11": () => bundle(), "PATCH /ai-items/12": () => bundle() }));
    renderApp("/insights?anomaly=1");
    const recs = await screen.findByRole("list", { name: "Recommendations" });
    const first = within(recs).getAllByRole("listitem")[0];
    fireEvent.click(within(first).getByRole("button", { name: /Edit/ }));
    fireEvent.change(within(first).getByLabelText("Edit text"), { target: { value: "New text with $10,397" } });
    fireEvent.click(within(first).getByRole("button", { name: "Save edit" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/ai-items/11" && JSON.parse(String(c.body)).action === "edit")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.path === "/ai-items/11")!.body))).toEqual({ action: "edit", text: "New text with $10,397" });
    fireEvent.change(screen.getByLabelText("Effort for recommendation 2"), { target: { value: "3" } });
    await waitFor(() => expect(calls.some((c) => c.path === "/ai-items/12")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.path === "/ai-items/12")!.body))).toEqual({ action: "rescore", effort: 3 });
  });

  it("shows inputs sent to the model and review history", async () => {
    mockApi(routes({
      "GET /insights": () => bundle(),
      "GET /ai-items/10/history": () => [{ id: 1, action: "approve", reviewer: "olivia", comment: null, before_text: null, after_text: null, created_at: "2026-12-18T10:00:00Z" }],
    }));
    renderApp("/insights?anomaly=1");
    const facts = await screen.findByTestId("facts-table");
    expect(within(facts).getByText("CVR change, window vs baseline")).toBeInTheDocument();
    const panel = screen.getByTestId("insight-panel");
    fireEvent.click(within(panel).getAllByRole("button", { name: /History/ })[0]);
    const hist = await screen.findByRole("list", { name: "Review history" });
    await waitFor(() => expect(hist).toHaveTextContent("approve by olivia"));
  });

  it("surfaces generation errors", async () => {
    mockApi(routes({
      "GET /insights": () => null,
      "POST /insights/generate": () => new Response(JSON.stringify({ detail: { message: "The model did not return a usable answer." } }), { status: 502 }),
    }));
    renderApp("/insights?anomaly=1");
    fireEvent.click(await screen.findByRole("button", { name: /Generate insight/ }));
    expect(await screen.findByText("The model did not return a usable answer.")).toBeInTheDocument();
  });
});
