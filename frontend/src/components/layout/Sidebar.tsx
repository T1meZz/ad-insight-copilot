import { NavLink } from "react-router-dom";
import { NAV } from "../../lib/nav";
import { cn } from "../../lib/cn";

export function Sidebar() {
  return (
    <aside className="fixed inset-y-0 left-0 z-40 flex w-60 flex-col border-r border-slate-200 bg-white">
      <div className="flex h-14 items-center gap-2.5 border-b border-slate-100 px-5">
        <img src="/favicon.svg" alt="" className="h-7 w-7" />
        <div className="leading-tight">
          <div className="text-sm font-semibold text-slate-900">AdInsight</div>
          <div className="text-[11px] font-medium uppercase tracking-wider text-slate-400">Copilot</div>
        </div>
      </div>
      <nav className="flex-1 overflow-y-auto px-3 py-4" aria-label="Main">
        {(["Insights", "Optimization"] as const).map((group) => (
          <div key={group} className="pb-3">
            <div className="px-3 pb-1 text-[11px] font-medium text-slate-400">{group}</div>
            {NAV.filter((n) => n.group === group).map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === "/"}
                className={({ isActive }) =>
                  cn(
                    "flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition-colors",
                    isActive ? "bg-brand-50 text-brand-700" : "text-slate-600 hover:bg-slate-50 hover:text-slate-900",
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                {label}
              </NavLink>
            ))}
          </div>
        ))}
      </nav>
      <div className="border-t border-slate-100 px-5 py-3 text-[11px] leading-relaxed text-slate-400">
        Metrics are computed deterministically in Python. AI only explains them.
      </div>
    </aside>
  );
}
