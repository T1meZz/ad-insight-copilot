import { CircleAlert, OctagonAlert, TriangleAlert } from "lucide-react";
import type { Severity } from "../../api/types";
import { Badge } from "../ui/Badge";

const MAP = {
  high: { tone: "danger", label: "High", Icon: OctagonAlert },
  medium: { tone: "warning", label: "Medium", Icon: TriangleAlert },
  low: { tone: "neutral", label: "Low", Icon: CircleAlert },
} as const;

export function SeverityBadge({ severity }: { severity: Severity }) {
  const { tone, label, Icon } = MAP[severity];
  return <Badge tone={tone}><Icon className="h-3 w-3" aria-hidden />{label}</Badge>;
}
