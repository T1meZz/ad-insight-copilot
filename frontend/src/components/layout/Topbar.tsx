import { useQuery } from "@tanstack/react-query";
import { Bot, CircleAlert, Database, Menu } from "lucide-react";
import { useLocation } from "react-router-dom";
import { api, type Health, type LLMSettings } from "../../api/client";
import { setLang, useLang } from "../../i18n/core";
import { cn } from "../../lib/cn";
import { NAV } from "../../lib/nav";
import { Badge } from "../ui/Badge";

export function Topbar({ menuOpen, onMenu }: { menuOpen: boolean; onMenu: () => void }) {
  const { pathname } = useLocation();
  const lang = useLang();
  const current = NAV.find((n) => (n.to === "/" ? pathname === "/" : pathname.startsWith(n.to)));
  const health = useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/health"), retry: 1 });
  const llm = useQuery({ queryKey: ["llm-settings"], queryFn: () => api<LLMSettings>("/settings/llm"), retry: 1 });

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-slate-200 bg-white/85 px-4 backdrop-blur sm:px-6 lg:px-8">
      <div className="flex min-w-0 items-center text-sm text-slate-500">
        <button type="button" aria-label="Open menu" aria-expanded={menuOpen} aria-controls="side-menu" onClick={onMenu} className="-ml-2 mr-1 rounded p-2 text-slate-600 hover:bg-slate-100 lg:hidden"><Menu className="h-5 w-5" /></button>
        <span className="hidden text-slate-400 sm:inline">AdInsight</span>
        <span className="mx-2 hidden text-slate-300 sm:inline">/</span>
        <span className="truncate font-medium text-slate-800">{current?.label ?? "Not found"}</span>
      </div>
      <div className="flex shrink-0 items-center gap-2">
        <div role="group" aria-label="Language" className="mr-1 inline-flex rounded-md bg-slate-100 p-0.5">
          {([["en", "English"], ["zh", "中文"]] as const).map(([k, label]) => (
            <button key={k} type="button" lang={k === "zh" ? "zh-CN" : "en"} aria-pressed={lang === k} onClick={() => setLang(k)} translate="no"
              className={cn("whitespace-nowrap rounded px-2 py-0.5 text-xs font-medium focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-500", lang === k ? "bg-white text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900")}>{label}</button>
          ))}
        </div>
        {health.isError && (
          <Badge tone="danger"><CircleAlert className="h-3 w-3" />Backend unreachable</Badge>
        )}
        {health.data && (
          <Badge tone="success" className="hidden md:inline-flex"><Database className="h-3 w-3" />API {health.data.version}</Badge>
        )}
        {llm.data && (
          <Badge className="hidden md:inline-flex" tone={llm.data.is_mock ? "warning" : llm.data.configured ? "brand" : "danger"}>
            <Bot className="h-3 w-3" />
            {llm.data.is_mock ? "Mock LLM" : `${llm.data.model}${llm.data.configured ? "" : " · no API key"}`}
          </Badge>
        )}
      </div>
    </header>
  );
}
