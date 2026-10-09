import type { ReactNode } from "react";
import { Inbox } from "lucide-react";

interface EmptyStateProps {
  icon?: ReactNode;
  title: string;
  description: string;
  action?: ReactNode;
  className?: string;
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  className = "",
}: EmptyStateProps) {
  return (
    <div
      className={`flex flex-col items-center justify-center rounded-xl border border-dashed border-[#26313d] bg-[#121821]/40 p-10 text-center ${className}`}
    >
      <div className="mb-3 rounded-full bg-[#18212c] p-3 text-[#64717f]">
        {icon || <Inbox size={24} />}
      </div>
      <h4 className="text-sm font-semibold text-[#f3f6f8]">{title}</h4>
      <p className="mt-1 max-w-sm text-xs text-[#9aa7b4]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
