import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { NAV } from "./lib/nav";
import { mockApi, renderApp, SYSTEM_ROUTES } from "./test/mockApi";

describe("App shell", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("renders all navigation entries", () => {
    mockApi({ ...SYSTEM_ROUTES, "GET /datasets": () => [] });
    renderApp("/");
    const nav = screen.getByRole("navigation", { name: "Main" });
    for (const item of NAV) expect(within(nav).getByText(item.label)).toBeInTheDocument();
  });

  it.each(NAV.map((n) => [n.to]))("route %s renders a page heading", async (path) => {
    mockApi({ ...SYSTEM_ROUTES, "GET /datasets": () => [] });
    renderApp(path);
    expect(await screen.findByRole("heading", { level: 1 })).toBeInTheDocument();
  });

  it("shows Mock LLM badge from backend settings", async () => {
    mockApi({ ...SYSTEM_ROUTES, "GET /datasets": () => [] });
    renderApp("/");
    expect(await screen.findByText("Mock LLM")).toBeInTheDocument();
  });

  it("shows backend-unreachable state", async () => {
    mockApi({});
    renderApp("/");
    expect(await screen.findByText("Backend unreachable", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(await screen.findByText(/Could not reach the backend/)).toBeInTheDocument();
  });

  it("renders a not-found page for unknown routes", () => {
    mockApi({ ...SYSTEM_ROUTES, "GET /datasets": () => [] });
    renderApp("/does-not-exist");
    expect(screen.getByText("Page not found")).toBeInTheDocument();
  });
});
