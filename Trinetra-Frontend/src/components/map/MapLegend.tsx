import { useState } from "react";
import { ChevronUp, ChevronDown, Info } from "lucide-react";

export function MapLegend() {
  const [collapsed, setCollapsed] = useState(false);

  const risks = [
    { label: "Critical", color: "#ef4444" },
    { label: "High", color: "#f97316" },
    { label: "Moderate", color: "#eab308" },
    { label: "Low", color: "#22c55e" },
  ];

  const classifications = [
    { label: "Industry", shape: "●" },
    { label: "Others", shape: "◆" },
  ];

  return (
    <div className="absolute bottom-5 left-4 z-20 w-64 rounded-xl border border-[#26313d] bg-[#121821]/95 p-3 shadow-2xl backdrop-blur-md">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[#64717f]">
          <Info size={11} className="text-cyan-400" />
          <span>MAP SYMBOLOGY</span>
        </div>
        <button
          onClick={() => setCollapsed(!collapsed)}
          className="rounded p-0.5 text-[#64717f] hover:text-[#f3f6f8]"
        >
          {collapsed ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
        </button>
      </div>

      {!collapsed && (
        <div className="mt-3 space-y-3">
          {/* Dual columns: Risk Color & Classification Shape */}
          <div className="grid grid-cols-2 gap-3">
            {/* Risk Colors */}
            <div>
              <div className="text-[9px] font-bold uppercase tracking-wider text-[#9aa7b4] mb-1.5">
                RISK LEVEL (COLOR)
              </div>
              <div className="space-y-1">
                {risks.map((r) => (
                  <div key={r.label} className="flex items-center gap-2 text-xs">
                    <span
                      className="h-2.5 w-2.5 rounded-full shrink-0"
                      style={{ backgroundColor: r.color }}
                    />
                    <span className="text-[11px] text-[#f3f6f8]">{r.label}</span>
                  </div>
                ))}
              </div>
            </div>

            {/* Classification Shapes */}
            <div>
              <div className="text-[9px] font-bold uppercase tracking-wider text-[#9aa7b4] mb-1.5">
                CLASS (SHAPE)
              </div>
              <div className="space-y-1">
                {classifications.map((c) => (
                  <div key={c.label} className="flex items-center gap-2 text-xs">
                    <span className="text-sm font-bold text-cyan-400 shrink-0 w-3 text-center">
                      {c.shape}
                    </span>
                    <span className="text-[11px] text-[#f3f6f8]">{c.label}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>

          <div className="border-t border-[#26313d] pt-2 flex items-center justify-between text-[10px] text-[#9aa7b4]">
            <div className="flex items-center gap-1.5">
              <span className="inline-block h-3 w-3 rounded border border-cyan-400/80 bg-[#18212c] text-center leading-none text-[8px] text-cyan-400">
                ▣
              </span>
              <span>Facility footprint</span>
            </div>
            <span className="text-[#64717f]">VIIRS 375m</span>
          </div>
        </div>
      )}
    </div>
  );
}
