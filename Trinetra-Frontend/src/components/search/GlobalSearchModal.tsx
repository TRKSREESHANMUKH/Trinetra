import { useState, useEffect, useRef } from "react";
import { Search, Building2, Flame, AlertTriangle, MapPin, ArrowRight, X } from "lucide-react";
import { useNavigate } from "react-router-dom";

interface SearchItem {
  id: string;
  type: "facility" | "event" | "alert" | "location";
  title: string;
  subtitle: string;
  badge?: string;
  badgeColor?: string;
  targetUrl: string;
}

const mockSearchIndex: SearchItem[] = [
  {
    id: "FAC-TG-001",
    type: "facility",
    title: "NTPC Ramagundam STPS",
    subtitle: "Thermal Power Station · Peddapalli, Telangana",
    badge: "Thermal Power",
    badgeColor: "text-amber-400 bg-amber-500/10 border-amber-500/30",
    targetUrl: "/map?facility=FAC-TG-001",
  },
  {
    id: "FAC-TG-002",
    type: "facility",
    title: "Hyderabad Pharma City Cluster",
    subtitle: "Bulk Drug Manufacturing · Rangareddy, Telangana",
    badge: "Chemical/Pharma",
    badgeColor: "text-purple-400 bg-purple-500/10 border-purple-500/30",
    targetUrl: "/map?facility=FAC-TG-002",
  },
  {
    id: "FAC-TG-003",
    type: "facility",
    title: "Singareni Collieries OCP-III",
    subtitle: "Open Cast Coal Mining · Bhupalpally, Telangana",
    badge: "Mining",
    badgeColor: "text-orange-400 bg-orange-500/10 border-orange-500/30",
    targetUrl: "/map?facility=FAC-TG-003",
  },
  {
    id: "EVT-001",
    type: "event",
    title: "EVT-001 (Ramagundam Industrial Cluster)",
    subtitle: "FRP 182 MW · 94% Confidence · 420m to facility",
    badge: "CRITICAL RISK",
    badgeColor: "text-red-400 bg-red-500/10 border-red-500/30",
    targetUrl: "/events/EVT-001",
  },
  {
    id: "EVT-002",
    type: "event",
    title: "EVT-002 (Pharma City Stack Anomaly)",
    subtitle: "FRP 94 MW · 91% Confidence · Inside boundary",
    badge: "HIGH RISK",
    badgeColor: "text-orange-400 bg-orange-500/10 border-orange-500/30",
    targetUrl: "/events/EVT-002",
  },
  {
    id: "ALT-101",
    type: "alert",
    title: "ALT-101: Persistent Thermal Flare Exceedance",
    subtitle: "NTPC Ramagundam · High persistence (7.4h) · Unacknowledged",
    badge: "CRITICAL ALERT",
    badgeColor: "text-red-400 bg-red-500/10 border-red-500/30",
    targetUrl: "/alerts?alertId=ALT-101",
  },
  {
    id: "LOC-HYD",
    type: "location",
    title: "Hyderabad District Command",
    subtitle: "Telangana State Operations Center · 14 Active Hotspots",
    badge: "District Scope",
    badgeColor: "text-cyan-400 bg-cyan-500/10 border-cyan-500/30",
    targetUrl: "/map?scope=Hyderabad",
  },
  {
    id: "LOC-PED",
    type: "location",
    title: "Peddapalli District Industrial Belt",
    subtitle: "Heavy Industry Zone · Godavarikhani Corridor",
    badge: "District Scope",
    badgeColor: "text-cyan-400 bg-cyan-500/10 border-cyan-500/30",
    targetUrl: "/map?scope=Peddapalli",
  },
];

export function GlobalSearchModal({
  isOpen,
  onClose,
}: {
  isOpen: boolean;
  onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    if (isOpen) {
      setTimeout(() => inputRef.current?.focus(), 50);

      // Preserve existing reset behavior when the modal opens.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setQuery("");

      setSelectedIndex(0);
    }
  }, [isOpen]);

  const filteredItems = query.trim()
    ? mockSearchIndex.filter(
      (item) =>
        item.title.toLowerCase().includes(query.toLowerCase()) ||
        item.subtitle.toLowerCase().includes(query.toLowerCase()) ||
        item.badge?.toLowerCase().includes(query.toLowerCase())
    )
    : mockSearchIndex;

  const handleSelect = (item: SearchItem) => {
    navigate(item.targetUrl);
    onClose();
  };

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if (!isOpen) return;

      if (e.key === "Escape") {
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setSelectedIndex(
          (prev) => (prev + 1) % filteredItems.length
        );
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setSelectedIndex(
          (prev) =>
            (prev - 1 + filteredItems.length) %
            filteredItems.length
        );
      } else if (
        e.key === "Enter" &&
        filteredItems[selectedIndex]
      ) {
        e.preventDefault();
        handleSelect(filteredItems[selectedIndex]);
      }
    }

    window.addEventListener("keydown", handleKeyDown);

    return () =>
      window.removeEventListener("keydown", handleKeyDown);

    // The existing handler intentionally tracks the current modal/search state.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isOpen, filteredItems, selectedIndex]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-20 p-4">
      <div className="fixed inset-0 bg-black/75 backdrop-blur-sm" onClick={onClose} />

      <div className="relative w-full max-w-2xl overflow-hidden rounded-xl border border-[#26313d] bg-[#121821] shadow-2xl">
        {/* Search Header Input */}
        <div className="flex items-center border-b border-[#26313d] px-4 py-3 bg-[#0b0f14]/50">
          <Search size={18} className="text-[#64717f] mr-3" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIndex(0);
            }}
            placeholder="Search Facility, Event ID, Alert, State, District, Company..."
            className="w-full bg-transparent text-sm text-[#f3f6f8] placeholder:text-[#64717f] focus:outline-none"
          />
          {query && (
            <button onClick={() => setQuery("")} className="text-[#64717f] hover:text-[#f3f6f8] p-1">
              <X size={15} />
            </button>
          )}
          <kbd className="hidden sm:inline-block ml-3 rounded border border-[#26313d] bg-[#18212c] px-1.5 py-0.5 text-[10px] text-[#64717f]">
            ESC
          </kbd>
        </div>

        {/* Results List */}
        <div className="max-h-96 overflow-y-auto p-2">
          {filteredItems.length === 0 ? (
            <div className="py-12 text-center text-xs text-[#9aa7b4]">
              No results found for &ldquo;{query}&rdquo;
            </div>
          ) : (
            <div className="space-y-1">
              {filteredItems.map((item, idx) => {
                const isSelected = idx === selectedIndex;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => handleSelect(item)}
                    onMouseEnter={() => setSelectedIndex(idx)}
                    className={`flex w-full items-center justify-between rounded-lg p-3 text-left transition ${isSelected ? "bg-[#18212c] text-[#f3f6f8]" : "text-[#9aa7b4] hover:bg-[#18212c]/50"
                      }`}
                  >
                    <div className="flex items-center gap-3">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-[#26313d] bg-[#0b0f14] text-[#9aa7b4]">
                        {item.type === "facility" && <Building2 size={16} className="text-amber-400" />}
                        {item.type === "event" && <Flame size={16} className="text-red-400" />}
                        {item.type === "alert" && <AlertTriangle size={16} className="text-orange-400" />}
                        {item.type === "location" && <MapPin size={16} className="text-cyan-400" />}
                      </div>

                      <div>
                        <div className="flex items-center gap-2">
                          <span className="text-xs font-medium text-[#f3f6f8]">{item.title}</span>
                          {item.badge && (
                            <span
                              className={`rounded border px-1.5 py-0.2 text-[9px] font-semibold uppercase ${item.badgeColor || "text-[#9aa7b4] border-[#26313d]"
                                }`}
                            >
                              {item.badge}
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-[#64717f]">{item.subtitle}</div>
                      </div>
                    </div>

                    <ArrowRight
                      size={14}
                      className={`text-[#64717f] transition-opacity ${isSelected ? "opacity-100" : "opacity-0"}`}
                    />
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Footer shortcuts */}
        <div className="flex items-center justify-between border-t border-[#26313d] bg-[#0b0f14]/80 px-4 py-2 text-[10px] text-[#64717f]">
          <div className="flex items-center gap-3">
            <span>↑↓ Navigate</span>
            <span>↵ Select</span>
            <span>ESC Close</span>
          </div>
          <span>TRINETRA Unified Geospatial Index</span>
        </div>
      </div>
    </div>
  );
}
