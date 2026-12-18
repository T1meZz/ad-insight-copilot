import { useQuery } from "@tanstack/react-query";
import { Bot, CircleAlert, Database } from "lucide-react";
import { useLocation } from "react-router-dom";
import { api, type Health, type LLMSettings } from "../../api/client";
import { NAV } from "../../lib/nav";
import { Badge } from "../ui/Badge";

export function Topbar() {
  const { pathname } = useLocation();
  const current = NAV.find((n) => (n.to === "/" ? pathname === "/" : pathname.startsWith(n.to)));
  const health = useQuery({ queryKey: ["health"], queryFn: () => api<Health>("/health"), retry: 1 });
  const llm = useQuery({ queryKey: ["llm-settings"], queryFn: () => api<LLMSettings>("/settings/llm"), retry: 1 });

  return (
    <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-slate-200 bg-white/85 px-8 backdrop-blur">
      <div className="text-sm text-slate-500">
        <span className="text-slate-400">AdInsight</span>
        <span className="mx-2 text-slate-300">/</span>
        <span className="font-medium text-slate-800">{current?.label ?? "Not found"}</span>
      </div>
      <div className="flex items-center gap-2">
        {health.isError && (
          <Badge tone="danger"><CircleAlert className="h-3 w-3" />Backend unreachable</Badge>
        )}
        {health.data && (
          <Badge tone="success"><Database className="h-3 w-3" />API {health.data.version}</Badge>
        )}
        {llm.data && (
          <Badge tone={llm.data.is_mock ? "warning" : llm.data.configured ? "brand" : "danger"}>
            <Bot className="h-3 w-3" />
            {llm.data.is_mock ? "Mock LLM" : `${llm.data.model}${llm.data.configured ? "" : " · no API key"}`}
          </Badge>
        )}
      </div>
    </header>
  );
}
