import { useState, useRef, useEffect, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";

export interface DropdownOption<T = string> {
  value: T;
  label: string;
  icon?: ReactNode;
  description?: string;
}

interface DropdownProps<T = string> {
  value: T;
  options: DropdownOption<T>[];
  onChange: (value: T) => void;
  label?: string;
  className?: string;
  placeholder?: string;
}

export function Dropdown<T = string>({
  value,
  options,
  onChange,
  label,
  className = "",
  placeholder = "Select...",
}: DropdownProps<T>) {
  const [isOpen, setIsOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const selectedOption = options.find((opt) => opt.value === value);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  return (
    <div ref={containerRef} className={`relative inline-block text-left ${className}`}>
      {label && <label className="mb-1 block text-xs font-medium text-[#9aa7b4]">{label}</label>}
      <button
        type="button"
        onClick={() => setIsOpen(!isOpen)}
        className="flex h-9 w-full items-center justify-between gap-2 rounded-lg border border-[#26313d] bg-[#18212c] px-3 py-1.5 text-xs font-medium text-[#f3f6f8] transition hover:border-[#3a4755] hover:bg-[#202b37] focus:border-[#64717f] focus:outline-none"
      >
        <span className="flex items-center gap-2 truncate">
          {selectedOption?.icon}
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <ChevronDown size={14} className={`text-[#64717f] transition-transform duration-150 ${isOpen ? "rotate-180" : ""}`} />
      </button>

      {isOpen && (
        <div className="absolute right-0 z-50 mt-1.5 min-w-[180px] origin-top-right rounded-lg border border-[#26313d] bg-[#121821] p-1 shadow-xl ring-1 ring-black/50 focus:outline-none backdrop-blur-md">
          {options.map((opt) => {
            const isSelected = opt.value === value;
            return (
              <button
                key={String(opt.value)}
                type="button"
                onClick={() => {
                  onChange(opt.value);
                  setIsOpen(false);
                }}
                className={`flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-left text-xs transition ${
                  isSelected
                    ? "bg-[#18212c] font-semibold text-[#f3f6f8]"
                    : "text-[#9aa7b4] hover:bg-[#18212c]/60 hover:text-[#f3f6f8]"
                }`}
              >
                {opt.icon}
                <div className="flex-1 truncate">
                  <div>{opt.label}</div>
                  {opt.description && (
                    <div className="text-[10px] text-[#64717f]">{opt.description}</div>
                  )}
                </div>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
