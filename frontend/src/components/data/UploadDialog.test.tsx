import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { DEMO, mockApi, renderApp, SYSTEM_ROUTES } from "../../test/mockApi";
import { missingFields } from "./UploadDialog";

afterEach(() => vi.unstubAllGlobals());

describe("missingFields", () => {
  it("requires campaign id or name plus core metrics", () => {
    expect(missingFields({})).toEqual(["Date", "Impressions", "Clicks", "Spend", "Conversions", "Campaign ID or name"]);
    expect(missingFields({ date: "d", campaign_name: "c", impressions: "i", clicks: "k", spend: "s", conversions: "v" })).toEqual([]);
  });
});

describe("Upload flow", () => {
  it("previews, lets the user fix the mapping, uploads and shows the quality report", async () => {
    const uploaded = { ...DEMO, id: 5, name: "mine", is_synthetic: false, source_type: "upload",
      quality_report: { ...DEMO.quality_report!, rows_total: 3, rows_loaded: 2, rows_dropped: 1,
        errors: [{ code: "invalid_date", message: "Rows with an unparseable date were dropped.", count: 1, sample_rows: [3] }] } };
    const { calls } = mockApi({
      ...SYSTEM_ROUTES,
      "GET /datasets": () => [],
      "POST /datasets/preview": () => ({
        columns: ["when", "Campaign", "Impr", "Clicks", "Cost", "Conv"], row_count: 3,
        suggested_mapping: { date: null, campaign_name: "Campaign", impressions: "Impr", clicks: "Clicks", spend: "Cost", conversions: "Conv" },
        missing_required: ["date"], sample: [{ when: "2026-01-01", Campaign: "A", Impr: "10", Clicks: "1", Cost: "1", Conv: "0" }],
      }),
      "POST /datasets/upload": () => uploaded,
    });
    renderApp("/");
    fireEvent.click(await screen.findByRole("button", { name: /Upload data/ }));
    const file = new File(["when,Campaign\n"], "mine.csv", { type: "text/csv" });
    fireEvent.change(screen.getByTestId("file-input"), { target: { files: [file] } });

    expect(await screen.findByText(/Map the required fields to continue: Date/)).toBeInTheDocument();
    const importBtn = screen.getByRole("button", { name: /Import data/ });
    expect(importBtn).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Map Date"), { target: { value: "when" } });
    expect(importBtn).toBeEnabled();
    fireEvent.click(importBtn);

    expect(await screen.findByText("Upload complete")).toBeInTheDocument();
    expect(screen.getByText("Rows with an unparseable date were dropped.")).toBeInTheDocument();
    const up = calls.find((c) => c.path === "/datasets/upload")!;
    const mapping = JSON.parse((up.body as FormData).get("mapping") as string);
    expect(mapping.date).toBe("when");
    expect((up.body as FormData).get("name")).toBe("mine");
  });

  it("shows backend validation errors", async () => {
    mockApi({
      ...SYSTEM_ROUTES,
      "GET /datasets": () => [],
      "POST /datasets/preview": () => new Response(JSON.stringify({ detail: { message: "Unsupported file type. Upload a .csv or .xlsx file." } }), { status: 422 }),
    });
    renderApp("/");
    fireEvent.click(await screen.findByRole("button", { name: /Upload data/ }));
    fireEvent.change(screen.getByTestId("file-input"), { target: { files: [new File(["x"], "x.txt")] } });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Unsupported file type"));
  });
});
