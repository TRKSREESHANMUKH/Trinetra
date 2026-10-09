export type AlertStatus =
  | "New"
  | "Acknowledged"
  | "Investigating"
  | "Escalated"
  | "Resolved"
  | "Dismissed"
  | "Active"
  | "False Positive";

interface StatusBadgeProps {
  status: AlertStatus;
  size?: "sm" | "md";
  className?: string;
}

export function StatusBadge({
  status,
  size = "md",
  className = "",
}: StatusBadgeProps) {
  const styles: Record<AlertStatus, { bg: string; text: string; border: string }> = {
    New: {
      bg: "bg-blue-500/10",
      text: "text-blue-400",
      border: "border-blue-500/30",
    },
    Acknowledged: {
      bg: "bg-purple-500/10",
      text: "text-purple-400",
      border: "border-purple-500/30",
    },
    Investigating: {
      bg: "bg-amber-500/10",
      text: "text-amber-400",
      border: "border-amber-500/30",
    },
    Escalated: {
      bg: "bg-red-500/10",
      text: "text-red-400",
      border: "border-red-500/30",
    },
    Resolved: {
      bg: "bg-emerald-500/10",
      text: "text-emerald-400",
      border: "border-emerald-500/30",
    },
    Dismissed: {
      bg: "bg-gray-500/10",
      text: "text-gray-400",
      border: "border-gray-500/30",
    },
    Active: {
      bg: "bg-red-500/10",
      text: "text-red-400",
      border: "border-red-500/30",
    },
    "False Positive": {
      bg: "bg-zinc-500/10",
      text: "text-zinc-400",
      border: "border-zinc-500/30",
    },
  };

  const current = styles[status] || styles.New;
  const sizeClasses = size === "sm" ? "px-2 py-0.5 text-[10px]" : "px-2.5 py-1 text-xs";

  return (
    <span
      className={`inline-flex items-center rounded-md border font-medium uppercase tracking-wider ${sizeClasses} ${current.bg} ${current.text} ${current.border} ${className}`}
    >
      {status}
    </span>
  );
}
