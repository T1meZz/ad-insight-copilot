import { fireEvent, screen, within } from "@testing-library/react";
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

  it("shows the demo notice only on a public demo and asks before resetting", async () => {
    const { calls } = mockApi({ ...SYSTEM_ROUTES, "GET /datasets": () => [], "GET /demo/status": () => ({ public_demo: true, idle_minutes: 60 }), "POST /demo/reset": () => new Response(JSON.stringify({ detail: { message: "Another action is still running." } }), { status: 409 }) });
    renderApp("/");
    fireEvent.click(await screen.findByRole("button", { name: "Reset my demo" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Delete my changes" }));
    expect(await screen.findByText("Another action is still running.")).toBeInTheDocument();
  });

  it("shows no demo notice on a normal installation", async () => {
    mockApi({ ...SYSTEM_ROUTES, "GET /datasets": () => [], "GET /demo/status": () => ({ public_demo: false, idle_minutes: 60 }) });
    renderApp("/");
    await screen.findByText("Mock LLM");
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("opens the side menu as a drawer and closes it by key, backdrop and navigation", async () => {
    mockApi({ ...SYSTEM_ROUTES, "GET /datasets": () => [] });
    renderApp("/");
    const menu = document.getElementById("side-menu")!;
    const open = () => fireEvent.click(screen.getByRole("button", { name: "Open menu" }));
    expect(menu).toHaveClass("invisible", "lg:visible");
    open();
    expect(menu).not.toHaveClass("invisible");
    expect(screen.getByRole("button", { name: "Close menu" })).toHaveFocus();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(menu).toHaveClass("invisible");
    open();
    fireEvent.click(screen.getByTestId("menu-backdrop"));
    expect(menu).toHaveClass("invisible");
    open();
    fireEvent.click(screen.getByText("Knowledge Base"));
    expect(menu).toHaveClass("invisible");
    expect(await screen.findByRole("heading", { level: 1, name: "Knowledge Base" })).toBeInTheDocument();
  });
});
