import { useState, useRef, useEffect } from "react";
import { useAuth } from "../../features/authentication/AuthContext";
import { type UserRole, ROLE_PRESETS } from "../../types/user";
import { Shield, ChevronDown, Check } from "lucide-react";

export function RoleSwitcherDropdown() {
  const { user, switchRole } = useAuth();
  const [isOpen, setIsOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    function handleClickOutside(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  if (!user) return null;

  const currentPreset = ROLE_PRESETS[user.role];

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-2 rounded-lg border border-[#26313d] bg-[#121821] px-2.5 py-1.5 text-xs text-[#f3f6f8] transition hover:border-[#3a4755] hover:bg-[#18212c]"
        title="Switch User Role (Demo / Judge Evaluation)"
      >
        <Shield size={13} className="text-cyan-400" />
        <div className="flex items-center gap-1.5 text-left">
          <span className="font-semibold text-xs text-[#f3f6f8]">{currentPreset.badge}</span>
          <span className="text-[10px] text-[#9aa7b4]">({user.role})</span>
        </div>
        <ChevronDown size={12} className={`text-[#64717f] transition-transform ${isOpen ? "rotate-180" : ""}`} />
      </button>

      {isOpen && (
        <div className="absolute right-0 top-full mt-2 w-80 rounded-xl border border-[#26313d] bg-[#121821] p-2 shadow-2xl backdrop-blur-xl z-50">
          <div className="px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-[#64717f] border-b border-[#26313d] mb-1">
            Judge & Evaluation Role Switcher
          </div>

          <div className="space-y-1">
            {(Object.keys(ROLE_PRESETS) as UserRole[]).map((roleKey) => {
              const preset = ROLE_PRESETS[roleKey];
              const isSelected = user.role === roleKey;

              return (
                <button
                  key={roleKey}
                  type="button"
                  onClick={() => {
                    switchRole(roleKey);
                    setIsOpen(false);
                  }}
                  className={`flex w-full items-start justify-between rounded-lg p-2.5 text-left transition ${
                    isSelected
                      ? "bg-[#18212c] text-[#f3f6f8] border border-[#3a4755]"
                      : "text-[#9aa7b4] hover:bg-[#18212c]/60 hover:text-[#f3f6f8]"
                  }`}
                >
                  <div className="space-y-0.5 pr-2">
                    <div className="flex items-center gap-2">
                      <span className="text-xs font-semibold text-[#f3f6f8]">{preset.badge}</span>
                      <span className="rounded bg-[#26313d] px-1.5 py-0.2 text-[9px] text-[#9aa7b4] uppercase">
                        {roleKey}
                      </span>
                    </div>
                    <div className="text-[10px] text-[#9aa7b4]">{preset.title}</div>
                    <div className="text-[10px] text-[#64717f] leading-snug">{preset.description}</div>
                  </div>
                  {isSelected && <Check size={14} className="text-cyan-400 mt-1 shrink-0" />}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
