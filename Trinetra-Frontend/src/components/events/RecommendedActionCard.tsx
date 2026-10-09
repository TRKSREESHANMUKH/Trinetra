import { useState } from "react";
import type { RecommendedAction } from "../../types/event";
import { useAuth } from "../../features/authentication/AuthContext";
import { Lightbulb, Send, CheckCircle2 } from "lucide-react";

interface RecommendedActionCardProps {
  action: RecommendedAction;
}

export function RecommendedActionCard({ action }: RecommendedActionCardProps) {
  const { user } = useAuth();
  const [triggeredAction, setTriggeredAction] = useState<string | null>(null);

  const handleActionClick = (label: string) => {
    setTriggeredAction(label);
    setTimeout(() => setTriggeredAction(null), 3000);
  };

  return (
    <div className="rounded-xl border border-cyan-500/30 bg-[#121821] p-5 shadow-lg space-y-4">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 border-b border-[#26313d] pb-3">
        <div>
          <div className="flex items-center gap-2">
            <Lightbulb size={16} className="text-cyan-400" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-[#f3f6f8]">
              Decision Support & Recommended Protocol
            </h3>
          </div>
          <p className="mt-0.5 text-xs text-[#9aa7b4]">
            AI-assisted incident recommendations (Framed as advisory guidance, never an automated command)
          </p>
        </div>

        <div className="flex items-center gap-2">
          <span className="rounded-full bg-cyan-500/10 border border-cyan-500/30 px-3 py-1 text-xs font-bold text-cyan-300 uppercase font-mono">
            {action.priority}
          </span>
        </div>
      </div>

      {/* Suggested numbered actions */}
      <div className="space-y-2">
        <div className="text-xs font-bold text-[#f3f6f8]">{action.headline}</div>
        <div className="space-y-2">
          {action.suggestions.map((suggestion, idx) => (
            <div
              key={idx}
              className="flex items-start gap-2.5 rounded-lg border border-[#26313d] bg-[#18212c]/60 p-3 text-xs text-[#d8dee4] leading-relaxed"
            >
              <CheckCircle2 size={15} className="text-cyan-400 shrink-0 mt-0.5" />
              <span>{suggestion}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Role-Gated Action Buttons */}
      <div className="border-t border-[#26313d] pt-4">
        <div className="flex items-center justify-between mb-2.5">
          <span className="text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
            Role-Authorized Operational Actions (Active Role: {user?.role})
          </span>
          {triggeredAction && (
            <span className="text-xs font-bold text-emerald-400 animate-pulse">
              ✓ {triggeredAction} Dispatched Successfully
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          {action.roleGatedActions.map((btn) => {
            const isAuthorized = user?.role === btn.role || user?.role === "National";
            return (
              <button
                key={btn.actionKey}
                type="button"
                onClick={() => handleActionClick(btn.label)}
                disabled={!isAuthorized}
                className={`flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-xs font-bold transition ${
                  btn.variant === "primary"
                    ? "bg-gradient-to-r from-orange-500 to-red-600 text-white hover:from-orange-600 hover:to-red-700 shadow-md shadow-orange-500/20"
                    : btn.variant === "danger"
                    ? "bg-red-500/20 border border-red-500/40 text-red-400 hover:bg-red-500/30"
                    : "bg-[#18212c] border border-[#26313d] text-[#f3f6f8] hover:bg-[#202b37]"
                } ${!isAuthorized ? "opacity-35 cursor-not-allowed" : ""}`}
                title={!isAuthorized ? `Authorized for ${btn.role} only` : undefined}
              >
                <Send size={12} />
                <span>{btn.label}</span>
                <span className="text-[9px] font-mono opacity-70">({btn.role})</span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
