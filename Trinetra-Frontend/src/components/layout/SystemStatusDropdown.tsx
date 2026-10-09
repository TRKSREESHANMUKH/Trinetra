import { useState, useRef, useEffect } from "react";
import { Activity, CheckCircle2, Database, Cpu, Radio, ChevronDown } from "lucide-react";

interface SubsystemStatus {
  name: string;
  category: string;
  status: "OK" | "DEGRADED" | "OFFLINE";
  latency: string;
  details: string;
}

const subsystems: SubsystemStatus[] = [
  {
    name: "NASA FIRMS NRT Ingestion",
    category: "Ingest",
    status: "OK",
    latency: "320ms",
    details: "VIIRS NOAA-20/21, Suomi-NPP 375m active",
  },
  {
    name: "PostgreSQL / PostGIS Spatial DB",
    category: "Storage",
    status: "OK",
    latency: "14ms",
    details: "Cluster healthy, 24k active geometries indexed",
  },
  {
    name: "ML Thermal Classifier (LightGBM/XGB)",
    category: "Inference",
    status: "OK",
    latency: "45ms",
    details: "94.2% mean calibration confidence",
  },
  {
    name: "FastAPI Geospatial Gateway",
    category: "API",
    status: "OK",
    latency: "28ms",
    details: "v2.4.0 operational, rate limits nominal",
  },
];

export function SystemStatusDropdown() {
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

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setIsOpen(!isOpen)}
        className="flex items-center gap-2 rounded-full border border-[#26313d] bg-[#121821] px-2.5 py-1 text-xs text-[#f3f6f8] transition hover:border-[#3a4755] hover:bg-[#18212c]"
        title="View Subsystem Health"
      >
        <span className="relative flex h-2 w-2">
          <span className="absolute inline-flex h-full w-full rounded-full bg-emerald-400/50" />
          <span className="relative inline-flex h-2 w-2 rounded-full bg-emerald-500" />
        </span>
        <span className="font-medium text-[11px] text-[#f3f6f8]">Synced with NASA FIRMS</span>
        <span className="hidden text-[10px] text-[#9aa7b4] md:inline">· 2 min ago</span>
        <ChevronDown size={12} className={`text-[#64717f] transition-transform ${isOpen ? "rotate-180" : ""}`} />
      </button>

      {isOpen && (
        <div className="absolute right-0 top-full mt-2 w-80 rounded-xl border border-[#26313d] bg-[#121821] p-4 shadow-2xl backdrop-blur-xl z-50">
          <div className="flex items-center justify-between border-b border-[#26313d] pb-2.5">
            <div className="flex items-center gap-2">
              <Activity size={14} className="text-emerald-400" />
              <span className="text-xs font-semibold uppercase tracking-wider text-[#f3f6f8]">
                Telemetry & Health
              </span>
            </div>
            <span className="rounded-full bg-emerald-500/10 px-2 py-0.5 text-[10px] font-bold text-emerald-400 border border-emerald-500/20">
              100% OPERATIONAL
            </span>
          </div>

          <div className="mt-3 space-y-2.5">
            {subsystems.map((sub) => (
              <div
                key={sub.name}
                className="flex items-start justify-between rounded-lg border border-[#26313d]/60 bg-[#18212c]/40 p-2 text-xs"
              >
                <div className="space-y-0.5">
                  <div className="flex items-center gap-1.5 font-medium text-[#f3f6f8]">
                    {sub.category === "Ingest" && <Radio size={12} className="text-cyan-400" />}
                    {sub.category === "Storage" && <Database size={12} className="text-purple-400" />}
                    {sub.category === "Inference" && <Cpu size={12} className="text-amber-400" />}
                    {sub.category === "API" && <CheckCircle2 size={12} className="text-emerald-400" />}
                    <span>{sub.name}</span>
                  </div>
                  <p className="text-[10px] text-[#64717f]">{sub.details}</p>
                </div>
                <span className="font-mono text-[10px] text-emerald-400">{sub.latency}</span>
              </div>
            ))}
          </div>

          <div className="mt-3 border-t border-[#26313d] pt-2 text-center text-[10px] text-[#64717f]">
            Continuous satellite heartbeat · Poll interval 60s
          </div>
        </div>
      )}
    </div>
  );
}
