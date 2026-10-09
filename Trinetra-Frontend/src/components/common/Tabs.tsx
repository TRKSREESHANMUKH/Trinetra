import type { ReactNode } from "react";

export interface TabItem<T = string> {
  id: T;
  label: string;
  count?: number;
  icon?: ReactNode;
  badgeColor?: string;
}

interface TabsProps<T = string> {
  tabs: TabItem<T>[];
  activeTab: T;
  onChange: (tabId: T) => void;
  variant?: "pills" | "underline";
  size?: "sm" | "md";
  className?: string;
}

export function Tabs<T = string>({
  tabs,
  activeTab,
  onChange,
  variant = "pills",
  size = "md",
  className = "",
}: TabsProps<T>) {
  const sizeStyles = {
    sm: "px-2.5 py-1 text-xs",
    md: "px-3.5 py-1.5 text-xs font-medium",
  };

  return (
    <div
      className={`flex items-center gap-1 ${
        variant === "underline" ? "border-b border-[#26313d]" : "rounded-lg bg-[#0b0f14] p-1 border border-[#26313d]"
      } ${className}`}
    >
      {tabs.map((tab) => {
        const isActive = tab.id === activeTab;
        return (
          <button
            key={String(tab.id)}
            type="button"
            onClick={() => onChange(tab.id)}
            className={`relative flex items-center gap-2 transition-all rounded-md ${sizeStyles[size]} ${
              variant === "pills"
                ? isActive
                  ? "bg-[#18212c] text-[#f3f6f8] shadow-sm font-semibold border border-[#3a4755]"
                  : "text-[#9aa7b4] hover:text-[#f3f6f8] hover:bg-[#121821]"
                : isActive
                ? "text-[#f3f6f8] font-semibold border-b-2 border-white -mb-px"
                : "text-[#9aa7b4] hover:text-[#f3f6f8]"
            }`}
          >
            {tab.icon}
            <span>{tab.label}</span>
            {typeof tab.count === "number" && (
              <span
                className={`rounded-full px-1.5 py-0.2 text-[10px] font-bold ${
                  tab.badgeColor || (isActive ? "bg-white/20 text-[#f3f6f8]" : "bg-[#18212c] text-[#64717f]")
                }`}
              >
                {tab.count}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
