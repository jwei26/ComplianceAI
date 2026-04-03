import { Badge } from "@/components/ui/badge";

const STATUS_CONFIG = {
  met: { label: "Met", className: "bg-green-100 text-green-800 hover:bg-green-100" },
  partial: { label: "Partial", className: "bg-yellow-100 text-yellow-800 hover:bg-yellow-100" },
  not_met: { label: "Not Met", className: "bg-red-100 text-red-800 hover:bg-red-100" },
};

export function StatusBadge({ status }: { status: "met" | "partial" | "not_met" }) {
  const config = STATUS_CONFIG[status];
  return (
    <Badge variant="outline" className={config.className}>
      {config.label}
    </Badge>
  );
}

export function ConfidenceBadge({ confidence }: { confidence: string }) {
  const cls =
    confidence === "high"
      ? "bg-blue-50 text-blue-700"
      : confidence === "medium"
      ? "bg-gray-50 text-gray-600"
      : "bg-gray-50 text-gray-400";
  return (
    <Badge variant="outline" className={cls}>
      {confidence}
    </Badge>
  );
}
