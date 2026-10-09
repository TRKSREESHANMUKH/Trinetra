export type RiskLevel = "Low" | "Moderate" | "High" | "Critical";

interface RiskBadgeProps {
  risk: RiskLevel;
  showDot?: boolean;
  size?: "sm" | "md";
  className?: string;
}

export function RiskBadge({
  risk,
  showDot = true,
  size = "md",
  className = "",
}: RiskBadgeProps) {
  const styles: Record<RiskLevel, { bg: string; text: string; border: string; dot: string }> = {
    Low: {
      bg: "bg-emerald-500/10",
      text: "text-emerald-400",
      border: "border-emerald-500/30",
      dot: "bg-emerald-500",
    },
    Moderate: {
      bg: "bg-amber-500/10",
      text: "text-amber-400",
      border: "border-amber-500/30",
      dot: "bg-amber-500",
    },
    High: {
      bg: "bg-orange-500/10",
      text: "text-orange-400",
      border: "border-orange-500/30",
      dot: "bg-orange-500",
    },
    Critical: {
      bg: "bg-red-500/10",
      text: "text-red-400",
      border: "border-red-500/30",
      dot: "bg-red-500",
    },
  };

  const current = styles[risk] || styles.Low;
  const sizeClasses = size === "sm" ? "px-2 py-0.5 text-[10px]" : "px-2.5 py-1 text-xs";

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md border font-semibold uppercase tracking-wider ${sizeClasses} ${current.bg} ${current.text} ${current.border} ${className}`}
    >
      {showDot && (
        <span
          className={`h-1.5 w-1.5 rounded-full ${current.dot} ${
            risk === "Critical" ? "animate-pulse" : ""
          }`}
        />
      )}
      <span>{risk}</span>
    </span>
  );
}
