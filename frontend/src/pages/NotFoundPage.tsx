import { Compass } from "lucide-react";
import { Link } from "react-router-dom";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";

export default function NotFoundPage() {
  return (
    <Card>
      <EmptyState icon={Compass} title="Page not found" description="The page you are looking for does not exist."
        action={<Link to="/" className="text-sm font-medium text-brand-600 hover:text-brand-700">Back to Overview</Link>} />
    </Card>
  );
}
