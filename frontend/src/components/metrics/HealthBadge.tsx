import { CircleCheck, CircleHelp, OctagonAlert, TriangleAlert } from "lucide-react";
import { HEALTH_RULE, type Health } from "../../lib/health";
import { Badge } from "../ui/Badge";

const MAP = {
  at_risk: { tone: "danger", label: "At risk", Icon: OctagonAlert },
  watch: { tone: "warning", label: "Watch", Icon: TriangleAlert },
  healthy: { tone: "success", label: "Healthy", Icon: CircleCheck },
  unknown: { tone: "neutral", label: "—", Icon: CircleHelp },
} as const;

export function HealthBadge({ health, reasons = [] }: { health: Health; reasons?: string[] }) {
  const { tone, label, Icon } = MAP[health];
  return (
    <span title={`${reasons.length ? reasons.join(", ") + ". " : ""}${HEALTH_RULE}`}>
      <Badge tone={tone}><Icon className="h-3 w-3" aria-hidden />{label}</Badge>
    </span>
  );
}
