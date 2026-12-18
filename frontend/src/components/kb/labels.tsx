import { BookMarked, FileText, Lightbulb, Sigma } from "lucide-react";
import type { KBDocType } from "../../api/types";
import { Badge } from "../ui/Badge";

export const DOC_TYPE: Record<KBDocType, { label: string; plural: string; Icon: typeof FileText }> = {
  metric_definition: { label: "Metric definition", plural: "Metric definitions", Icon: Sigma },
  strategy: { label: "Playbook", plural: "Playbooks", Icon: Lightbulb },
  case_study: { label: "Case study", plural: "Case studies", Icon: BookMarked },
  custom: { label: "Custom", plural: "Custom documents", Icon: FileText },
};
export const DOC_TYPE_ORDER: KBDocType[] = ["metric_definition", "strategy", "case_study", "custom"];

export function FictionalBadge() {
  return <Badge tone="warning" className="shrink-0">Fictional</Badge>;
}
