import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EvalRunOut } from "../api/types";
import { DEMO, mockApi, renderApp, SYSTEM_ROUTES } from "../test/mockApi";

const suites = {
  numeric_accuracy: { numeric_accuracy: 0.95, numbers_total: 40, via_placeholders: 36, typed_numbers_checked: 4, typed_number_violations: 2,
    first_attempt_validation_pass_rate: 0.6, usable_outputs: "5/5", report_narrative: { total: 12 }, seconds: 0.5 },
  anomaly_detection: { recall: 1, precision: 1, f1: 1, false_positive_incidents: 0, root_cause_correct: 1, held_out_seeds: [1, 2], held_out_recall: 1, held_out_precision: 0.9615, note: "tuned on demo seed" },
  factual_consistency: { citation_validity: 0.9, grounded_hypotheses: 1, contradiction_rate: 0.03, contradictions: 1, sentences_checked: 33, kb_citations: 20, llm_judge: "not implemented" },
  recommendation_validity: { rule_pass_rate: 0.8, recommendations: 15, rule_breakdown: { starts_with_verb: 1, specific: 0.8 }, category_hit_at_1: 0.8, category_hit_any: 1, human_acceptance_rate: null, human_decisions: 0 },
  latency: { llm_call: { n: 5, p50_ms: 2400, p95_ms: 3100, max_ms: 3300 }, end_to_end: { n: 5, p50_ms: 2600, p95_ms: 3300, max_ms: 3500 } },
  retrieval: { skipped: "Knowledge base unavailable: offline" },
};
const run = (id: number, over: Partial<EvalRunOut> = {}): EvalRunOut => ({
  id, name: `Run ${id}`, provider: "mock", model: "mock-template-v1", status: "done",
  config: { insight: "anomaly_insight.v1", report: "report_narrative.v1", embedding: "local", dataset_id: 1 },
  started_at: "2026-12-18T08:00:00Z", finished_at: "2026-12-18T08:00:06Z",
  summary: { is_mock: true, caveat: "Mock LLM: these scores measure the pipeline, not a language model.", dataset: { id: 1, name: "Demo", is_synthetic: true }, suites, seconds: 5.5 },
  ...over,
});

function routes(runs: EvalRunOut[], extra = {}) {
  return {
    ...SYSTEM_ROUTES, "GET /datasets": () => [DEMO], "GET /eval/runs": () => runs,
    "GET /eval/runs/1": () => ({ ...runs[0], results: [
      { id: 1, metric: "numeric_accuracy.incident", score: 0.9, passed: false, details: { campaign: "C03", bare_violations: 2 }, latency_ms: null },
      { id: 2, metric: "latency.pipeline", score: 2600, passed: null, details: { campaign: "C03" }, latency_ms: 2600 },
    ] }),
    ...extra,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("AI Evaluation page", () => {
  it("shows an empty state and no scores before any run", async () => {
    mockApi(routes([]));
    renderApp("/evaluation");
    expect(await screen.findByText("No evaluation runs yet")).toBeInTheDocument();
    expect(screen.queryByText(/%/)).not.toBeInTheDocument();
  });

  it("starts a run on the selected dataset", async () => {
    const { calls } = mockApi(routes([], { "POST /eval/runs": () => run(1, { status: "running", summary: null }) }));
    renderApp("/evaluation");
    const btn = await screen.findByRole("button", { name: /Run evaluation/ });
    await waitFor(() => expect(btn).toBeEnabled());
    fireEvent.click(btn);
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/eval/runs")).toBe(true));
    expect(JSON.parse(String(calls.find((c) => c.method === "POST")!.body))).toEqual({ dataset_id: 1 });
  });

  it("renders scorecards from the run summary with the mock caveat and skipped suites", async () => {
    mockApi(routes([run(1)]));
    renderApp("/evaluation");
    expect(await screen.findByTestId("mock-caveat")).toHaveTextContent("not a language model");
    expect(screen.getByTestId("suite-numeric_accuracy")).toHaveTextContent("95.0%");
    expect(screen.getByTestId("suite-numeric_accuracy")).toHaveTextContent("Typed numbers not matching a fact2");
    expect(screen.getByTestId("suite-factual_consistency")).toHaveTextContent("1 in 33 sentences");
    expect(screen.getByTestId("suite-recommendation_validity")).toHaveTextContent("— (0 reviews)");
    expect(screen.getByTestId("suite-latency")).toHaveTextContent("2.60 s");
    expect(screen.getByTestId("suite-retrieval")).toHaveTextContent("Skipped: Knowledge base unavailable: offline");
    const cases = await screen.findByTestId("case-table");
    expect(within(cases).getAllByRole("row")).toHaveLength(3);
    fireEvent.click(screen.getByLabelText("Failed only"));
    expect(within(cases).getAllByRole("row")).toHaveLength(2);
  });

  it("history compares runs and selecting a row switches the view", async () => {
    const real = run(2, { provider: "anthropic", model: "claude-opus-5-5", name: "Real model",
      summary: { ...run(2).summary!, is_mock: false, caveat: null } });
    mockApi(routes([real, run(1)], { "GET /eval/runs/2": () => ({ ...real, results: [] }) }));
    renderApp("/evaluation");
    const hist = await screen.findByTestId("run-history");
    const rows = within(hist).getAllByRole("row").slice(1);
    expect(rows[0]).toHaveTextContent("claude-opus-5-5") ;
    expect(rows[1]).toHaveTextContent("Mock");
    expect(screen.queryByTestId("mock-caveat")).not.toBeInTheDocument();
    fireEvent.click(rows[1]);
    expect(await screen.findByTestId("mock-caveat")).toBeInTheDocument();
  });

  it("shows failed and running states", async () => {
    mockApi(routes([run(1, { status: "failed", summary: { error: "Dataset not found" } })]));
    renderApp("/evaluation");
    expect(await screen.findByText("Dataset not found")).toBeInTheDocument();
  });
});
