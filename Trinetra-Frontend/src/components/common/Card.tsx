import type { HTMLAttributes } from "react";

type CardProps = HTMLAttributes<HTMLDivElement>;

export function Card({
  className = "",
  children,
  ...props
}: CardProps) {
  return (
    <div
      className={`rounded-xl border border-[#26313d] bg-[#121821] ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}