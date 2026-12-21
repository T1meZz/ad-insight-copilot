import { BarChart3, BookOpen, Database, FileText, FlaskConical, Gauge, GraduationCap, LayoutDashboard, RefreshCcwDot, Settings2, Sparkles, type LucideIcon } from "lucide-react";

export interface NavItem { to: string; label: string; icon: LucideIcon; description: string; group: "Insights" | "Optimization" }

export const NAV: NavItem[] = [
  { to: "/", label: "Overview", icon: LayoutDashboard, description: "Account-level KPIs, trends and top anomalies", group: "Insights" },
  { to: "/campaigns", label: "Campaign Analytics", icon: BarChart3, description: "Drill into campaigns, ad groups and dimensions", group: "Insights" },
  { to: "/insights", label: "AI Insights", icon: Sparkles, description: "Anomaly explanations and prioritized recommendations", group: "Insights" },
  { to: "/knowledge", label: "Knowledge Base", icon: BookOpen, description: "Metric definitions, playbooks and case studies", group: "Insights" },
  { to: "/reports", label: "Report Generator", icon: FileText, description: "Client-ready Campaign Performance Reports", group: "Insights" },
  { to: "/evaluation", label: "AI Evaluation", icon: FlaskConical, description: "Measure accuracy, consistency and latency", group: "Insights" },
  { to: "/optimize", label: "Optimization Campaigns", icon: RefreshCcwDot, description: "Closed-loop optimization rounds", group: "Optimization" },
  { to: "/learning", label: "Learning Center", icon: GraduationCap, description: "What has been proven, and how sure we are", group: "Optimization" },
  { to: "/dsp", label: "DSP Integration", icon: Database, description: "Connections, sync and governance", group: "Optimization" },
  { to: "/business", label: "Business Setup", icon: Settings2, description: "KPIs, formulas and field mapping", group: "Optimization" },
  { to: "/benchmark", label: "Benchmark Center", icon: Gauge, description: "Measured results against known answers", group: "Optimization" },
];
