import type { HTMLAttributes } from "react";

export type BadgeVariant = "default" | "success" | "warning" | "orange" | "danger" | "info";

export type BadgeProps = HTMLAttributes<HTMLSpanElement> & {
  variant?: BadgeVariant;
  size?: "sm" | "md";
};

export function Badge({
  variant = "default",
  size = "md",
  className = "",
  children,
  ...props
}: BadgeProps) {
  const variants: Record<BadgeVariant, string> = {
    default: "bg-[#18212c] text-[#9aa7b4] border border-[#26313d]",
    success: "bg-emerald-500/10 text-emerald-400 border border-emerald-500/30",
    warning: "bg-amber-500/10 text-amber-400 border border-amber-500/30",
    orange: "bg-orange-500/10 text-orange-400 border border-orange-500/30",
    danger: "bg-red-500/10 text-red-400 border border-red-500/30",
    info: "bg-blue-500/10 text-blue-400 border border-blue-500/30",
  };

  const sizes = {
    sm: "px-2 py-0.5 text-[10px]",
    md: "px-2.5 py-1 text-xs",
  };

  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-md font-medium leading-none ${sizes[size]} ${variants[variant]} ${className}`}
      {...props}
    >
      {children}
    </span>
  );
}
