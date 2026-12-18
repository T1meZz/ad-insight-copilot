import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { KBDoc } from "../api/types";
import { mockApi, renderApp, SYSTEM_ROUTES } from "../test/mockApi";

const doc = (id: number, title: string, doc_type: KBDoc["doc_type"], over: Partial<KBDoc> = {}): KBDoc => ({
  id, title, doc_type, source: "builtin", is_fictional: doc_type === "case_study", file_name: `${id}.md`,
  tags: ["tag"], chunk_count: 3, created_at: "2026-12-18T00:00:00Z", ...over,
});
const DOCS = [
  doc(1, "Conversion metrics — Conversions, CVR and CPA", "metric_definition"),
  doc(2, "Playbook — Conversion tracking QA", "strategy"),
  doc(3, "Fictional case study: conversions vanished after a site migration", "case_study"),
  doc(4, "Agency note", "custom", { source: "upload" }),
];

function routes(extra = {}) {
  return {
    ...SYSTEM_ROUTES,
    "GET /datasets": () => [],
    "GET /kb/status": () => ({ embedding_provider: "local", embedding_model: "all-MiniLM-L6-v2", documents: 4, chunks: 10, indexed_chunks: 10, available: true, error: null }),
    "GET /kb/documents": () => DOCS,
    "GET /kb/documents/3": () => ({ ...DOCS[2], content: "# Fictional case study: conversions vanished\n\n> **Fictional.** Invented.\n\n## Situation\nZero leads." }),
    "GET /kb/documents/4": () => ({ ...DOCS[3], content: "## Rule\nCap weekend spend." }),
    "POST /kb/search": (_u: URL, init?: RequestInit) => {
      const body = JSON.parse(String(init?.body));
      return { query: body.query, latency_ms: 42, embedding_model: "all-MiniLM-L6-v2", hits: [
        { chunk_id: "kb3_5", document_id: 3, title: DOCS[2].title, doc_type: "case_study", section: "Lessons", is_fictional: true,
          text: `${DOCS[2].title} — Lessons\nZero conversions with normal clicks is almost always a measurement problem.`, score: 0.7512 },
      ] };
    },
    ...extra,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("Knowledge Base page", () => {
  it("shows status and documents grouped by type with fictional labels", async () => {
    mockApi(routes());
    renderApp("/knowledge");
    expect(await screen.findByTestId("kb-status")).toHaveTextContent("4 documents · 10 indexed sections · embeddings: all-MiniLM-L6-v2");
    const nav = screen.getByRole("navigation", { name: "Documents" });
    expect(within(nav).getByText("Conversions vanished after a site migration")).toBeInTheDocument();
    expect(within(nav).getByText("Conversion tracking QA")).toBeInTheDocument();
    expect(within(nav).getByText("Custom documents")).toBeInTheDocument();
  });

  it("searches semantically, filters by type, and opens a result", async () => {
    const { calls } = mockApi(routes());
    renderApp("/knowledge");
    fireEvent.change(await screen.findByLabelText("Search the knowledge base"), { target: { value: "zero conversions" } });
    const results = await screen.findByRole("list", { name: "Search results" });
    expect(within(results).getByText("similarity 0.75")).toBeInTheDocument();
    expect(within(results).getByText("Fictional")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Case studies" }));
    await waitFor(() => {
      const last = calls.filter((c) => c.path === "/kb/search").at(-1)!;
      expect(JSON.parse(String(last.body))).toEqual({ query: "zero conversions", k: 8, doc_types: ["case_study"] });
    });
    fireEvent.click(within(results).getByRole("button"));
    const article = await screen.findByTestId("kb-document");
    expect(within(article).getByRole("heading", { level: 2, name: "Situation" })).toBeInTheDocument();
    expect(article).toHaveTextContent("Fictional. Invented.");
    expect(screen.queryByRole("button", { name: /Delete/ })).not.toBeInTheDocument(); // built-in
  });

  it("uploaded documents can be deleted", async () => {
    const { calls } = mockApi(routes({ "DELETE /kb/documents/4": () => new Response(null, { status: 204 }) }));
    renderApp("/knowledge?doc=4");
    fireEvent.click(await screen.findByRole("button", { name: /Delete/ }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/kb/documents/4")).toBe(true));
  });

  it("upload dialog sends file, type and fictional flag", async () => {
    const { calls } = mockApi(routes({ "POST /kb/documents": () => ({ ...DOCS[3], id: 9 }), "GET /kb/documents/9": () => ({ ...DOCS[3], id: 9, content: "x" }) }));
    renderApp("/knowledge");
    fireEvent.click(await screen.findByRole("button", { name: /Add document/ }));
    fireEvent.change(screen.getByTestId("kb-file-input"), { target: { files: [new File(["## A\nb"], "note.md")] } });
    expect(screen.getByLabelText("Title")).toHaveValue("note");
    fireEvent.change(screen.getByLabelText("Document type"), { target: { value: "strategy" } });
    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Add document" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/kb/documents")).toBe(true));
    const fd = calls.find((c) => c.path === "/kb/documents" && c.method === "POST")!.body as FormData;
    expect(fd.get("doc_type")).toBe("strategy");
    expect(fd.get("is_fictional")).toBe("true");
    expect(fd.get("title")).toBe("note");
  });

  it("shows when search is unavailable", async () => {
    mockApi(routes({ "GET /kb/status": () => ({ embedding_provider: "local", embedding_model: null, documents: 0, chunks: 0, indexed_chunks: 0, available: false, error: "model not downloaded" }) }));
    renderApp("/knowledge");
    expect(await screen.findByText(/Search unavailable: model not downloaded/)).toBeInTheDocument();
  });
});
