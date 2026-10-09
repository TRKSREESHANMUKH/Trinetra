import { useEffect, type ReactNode } from "react";
import { X } from "lucide-react";

interface DrawerProps {
  isOpen: boolean;
  onClose: () => void;
  title: ReactNode;
  children: ReactNode;
  width?: "sm" | "md" | "lg" | "xl";
}

export function Drawer({
  isOpen,
  onClose,
  title,
  children,
  width = "md",
}: DrawerProps) {
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    if (isOpen) {
      document.addEventListener("keydown", handleKeyDown);
    }
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  const widthClasses = {
    sm: "w-80",
    md: "w-96",
    lg: "w-[450px]",
    xl: "w-[560px]",
  };

  return (
    <div className="fixed inset-0 z-50 overflow-hidden">
      <div
        className="absolute inset-0 bg-black/50 backdrop-blur-xs transition-opacity"
        onClick={onClose}
      />
      <div className="pointer-events-none fixed inset-y-0 right-0 flex max-w-full pl-10">
        <div
          className={`pointer-events-auto ${widthClasses[width]} border-l border-[#26313d] bg-[#121821] shadow-2xl flex flex-col`}
        >
          {/* Header */}
          <div className="flex items-center justify-between border-b border-[#26313d] px-5 py-4">
            <div className="font-semibold text-sm text-[#f3f6f8]">{title}</div>
            <button
              onClick={onClose}
              className="rounded-lg p-1.5 text-[#9aa7b4] hover:bg-[#18212c] hover:text-[#f3f6f8]"
            >
              <X size={18} />
            </button>
          </div>

          {/* Content */}
          <div className="flex-1 overflow-y-auto p-5">{children}</div>
        </div>
      </div>
    </div>
  );
}
