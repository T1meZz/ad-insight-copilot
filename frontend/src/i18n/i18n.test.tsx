import { fireEvent, render, screen, within } from "@testing-library/react";
import { execFileSync } from "node:child_process";
import { act } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import backendDict from "../../../backend/app/i18n/zh.json";
import fixtures from "../test/fixtures/v2.json";
import { mockApi, renderApp, SYSTEM_ROUTES, type Handler } from "../test/mockApi";
import { NAV } from "../lib/nav";
import { Markdown } from "../components/kb/Markdown";
import cases from "./cases.json";
import { setLang, t } from "./core";
import zh from "./zh.json";

const v2 = Object.fromEntries(Object.entries(fixtures).map(([k, v]) => [`GET /v2${k}`, (() => v) as Handler]));
const boot = (over: Record<string, Handler> = {}) => mockApi({ ...SYSTEM_ROUTES, "GET /datasets": () => [], ...v2, ...over });
afterEach(() => { act(() => setLang("en")); vi.unstubAllGlobals(); });

describe("translation", () => {
  it("leaves English untouched", () => { expect(t("Start next round")).toBe("Start next round"); });
  it.each(Object.entries(cases))("%s", (en, want) => { setLang("zh"); expect(t(en)).toBe(want); });
  it("uses the same dictionary as the backend, and every placeholder survives", () => {
    expect(zh).toEqual(backendDict);
    const ids = (s: string) => [...s.matchAll(/\{#?(\d)\}/g)].map((m) => m[1]).sort().join();
    expect(Object.entries(zh).filter(([k, v]) => ids(k) !== ids(v) || !v)).toEqual([]);
  });
  it("translates mixed children without changing submitted values", () => {
    setLang("zh");
    const seen = vi.fn();
    render(<><p>Round {3}: {"Broaden the audience"}</p><select aria-label="Language" onChange={(e) => seen(e.target.value)}><option>higher</option><option>lower</option></select><code>Metric</code><span translate="no">Metric</span></>);
    expect(screen.getByText("第 3 轮：扩展受众")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("语言"), { target: { value: "lower" } });
    expect(seen).toHaveBeenCalledWith("lower");
    expect(screen.getAllByText("Metric")).toHaveLength(2);
  });
});

describe("documents", () => {
  it("shows client reports and knowledge documents exactly as written", () => {
    setLang("zh");
    render(<><Markdown original>{"## Key Metrics\n\nSpend"}</Markdown><Markdown>{"## Key Metrics"}</Markdown></>);
    expect(screen.getByText("Key Metrics")).toBeInTheDocument();
    expect(screen.getByText("Spend")).toBeInTheDocument();
    expect(screen.getByText("关键指标")).toBeInTheDocument();
  });
});

describe("development server", () => {
  it("does not pre-bundle a second copy of the translation runtime", () => {
    const script = "import('vite').then(v => v.resolveConfig({}, 'serve')).then(c => console.log(JSON.stringify(c.optimizeDeps.include)))";
    const include = JSON.parse(execFileSync(process.execPath, ["-e", script], { encoding: "utf8" })) as string[];
    expect(include).toContain("react/jsx-dev-runtime");
    expect(include.filter((d) => d.includes("i18n"))).toEqual([]);
  }, 15000);
});

describe("language switch", () => {
  it("starts in English, switches to Chinese, remembers the choice and switches back", async () => {
    boot(); renderApp("/optimize");
    expect(await screen.findByRole("heading", { name: "Optimization Campaigns" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "中文" }));
    expect(await screen.findByRole("heading", { name: "优化活动" })).toBeInTheDocument();
    expect(localStorage.getItem("adinsight.lang")).toBe("zh");
    expect(document.documentElement.lang).toBe("zh-CN");
    fireEvent.click(screen.getByRole("button", { name: "English" }));
    expect(await screen.findByRole("heading", { name: "Optimization Campaigns" })).toBeInTheDocument();
  });
  it("translates every menu entry", () => {
    setLang("zh"); boot(); renderApp("/");
    const nav = screen.getByRole("navigation", { name: "主导航" });
    for (const n of NAV) { expect(t(n.label)).toMatch(/[\u4e00-\u9fff]/); expect(within(nav).getByText(t(n.label))).toBeInTheDocument(); }
  });
  it("sends unchanged values to the server and asks for a Chinese report", async () => {
    setLang("zh");
    const { calls } = boot({ "POST /v2/strategies/1/review": () => ({}) });
    renderApp("/optimize/1?tab=report");
    expect((await screen.findByText("Markdown")).closest("a")).toHaveAttribute("href", expect.stringContaining("&lang=zh"));
    expect(calls.some((c) => c.url.search.includes("lang=zh"))).toBe(true);
  });
  // text that must stay English: names, formulas, model and field identifiers
  const ALLOWED = /^(AdInsight|Copilot|Mock|LLM|DSP|KPI|API|English|Markdown|Prospecting|Retargeting|Desktop|Agent|Shapley|Thompson|Bandit|ID|USD|UTC|CSV|XLSX|JSON|PDF|Home goods store|Pending campaign|SNIPS|IPS)$/;
  it.each(["/optimize", "/optimize/1?tab=workspace&round=1", "/optimize/1?tab=timeline", "/optimize/1?tab=causal&round=1", "/optimize/1?tab=experiments&round=1", "/optimize/1?tab=experiments&round=3", "/optimize/2?tab=strategies", "/learning", "/dsp", "/business", "/benchmark"])("%s has no untranslated sentences", async (path) => {
    setLang("zh"); boot(); renderApp(path);
    await screen.findByRole("heading", { level: 1 });
    await act(async () => { await new Promise((r) => setTimeout(r, 120)); });
    const left = [...document.querySelectorAll("main *")].flatMap((el) => (el.closest("code,[translate=no],.font-mono,input") ? [] : [...el.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent!.trim())))
      .filter((s) => /[a-z]{2,} [a-z]{2,}/i.test(s) && !ALLOWED.test(s) && !/^(Demo operator|Google Display|The Trade Desk|Amazon DSP|Mock DSP|Prospecting|Retargeting|Pending)/.test(s) && !/[\u4e00-\u9fff]/.test(s));
    expect([...new Set(left)]).toEqual([]);
  });
});
