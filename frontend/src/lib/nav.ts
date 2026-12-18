import { BarChart3, BookOpen, FileText, FlaskConical, LayoutDashboard, Sparkles, type LucideIcon } from "lucide-react";

export interface NavItem { to: string; label: string; icon: LucideIcon; description: string }

export const NAV: NavItem[] = [
  { to: "/", label: "Overview", icon: LayoutDashboard, description: "Account-level KPIs, trends and top anomalies" },
  { to: "/campaigns", label: "Campaign Analytics", icon: BarChart3, description: "Drill into campaigns, ad groups and dimensions" },
  { to: "/insights", label: "AI Insights", icon: Sparkles, description: "Anomaly explanations and prioritized recommendations" },
  { to: "/knowledge", label: "Knowledge Base", icon: BookOpen, description: "Metric definitions, playbooks and case studies" },
  { to: "/reports", label: "Report Generator", icon: FileText, description: "Client-ready Campaign Performance Reports" },
  { to: "/evaluation", label: "AI Evaluation", icon: FlaskConical, description: "Measure accuracy, consistency and latency" },
];
