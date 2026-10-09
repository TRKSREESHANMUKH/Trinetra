import { useState, useEffect } from "react";
import { useNavigate } from "react-router-dom";
import { Bell, Search, Flame } from "lucide-react";
import { SystemStatusDropdown } from "./SystemStatusDropdown";
import { GlobalSearchModal } from "../search/GlobalSearchModal";
import { useAuth } from "../../features/authentication/AuthContext";

export function Header() {
  const navigate = useNavigate();
  const [isSearchOpen, setIsSearchOpen] = useState(false);
  const [hasNotifications, setHasNotifications] = useState(true);
  const { user } = useAuth();

  // Keyboard shortcut Cmd/Ctrl + K to trigger search
  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key === "k") {
        e.preventDefault();
        setIsSearchOpen(true);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, []);

  return (
    <>
      <header className="fixed inset-x-0 top-0 z-40 h-16 border-b border-[#26313d] bg-[#0b0f14]/95 backdrop-blur-md">
        <div className="flex h-full items-center justify-between px-4 sm:px-6">
          {/* Left: Brand Identity */}
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-amber-500 via-orange-500 to-red-600 shadow-md shadow-orange-500/20">
              <Flame size={20} className="text-white fill-white" />
            </div>

            <div>
              <div className="flex items-center gap-2">
                <span className="text-base font-bold tracking-wider text-[#f3f6f8]">
                  TRINETRA
                </span>
                <span className="hidden rounded border border-[#26313d] bg-[#18212c] px-1.5 py-0.2 text-[9px] font-bold tracking-widest text-[#9aa7b4] uppercase sm:inline-block">
                  v2.0
                </span>
              </div>
              <div className="text-[10px] font-medium tracking-wider text-[#9aa7b4] uppercase">
                Industrial Thermal Intelligence
              </div>
            </div>
          </div>

          {/* Center: Global Search Bar */}
          <div className="flex flex-1 justify-center px-4 max-w-xl">
            <button
              type="button"
              onClick={() => setIsSearchOpen(true)}
              className="flex w-full items-center justify-between rounded-lg border border-[#26313d] bg-[#121821] px-3.5 py-2 text-xs text-[#64717f] transition hover:border-[#3a4755] hover:bg-[#18212c]/80 focus:outline-none"
            >
              <div className="flex items-center gap-2.5 truncate">
                <Search size={14} className="text-[#64717f]" />
                <span className="truncate">Search Facility, Event ID, Alert, District, Coordinates...</span>
              </div>
              <kbd className="hidden rounded border border-[#26313d] bg-[#18212c] px-1.5 py-0.5 text-[10px] text-[#9aa7b4] font-mono sm:inline-block">
                ⌘K
              </kbd>
            </button>
          </div>

          {/* Right: Controls & Role Matrix */}
          <div className="flex items-center gap-2.5 sm:gap-3">
            {/* System Status Pill */}
            <SystemStatusDropdown />

            {/* Notification Bell */}
            <button
              onClick={() => {
                setHasNotifications(false);
                navigate("/alerts");
              }}
              className="relative rounded-lg border border-[#26313d] bg-[#121821] p-2 text-[#9aa7b4] transition hover:border-[#3a4755] hover:bg-[#18212c] hover:text-[#f3f6f8]"
              aria-label="Alert Notifications"
              title="3 Critical Thermal Alerts Pending Review"
            >
              <Bell size={16} />
              {hasNotifications && (
                <span className="absolute -top-1 -right-1 flex h-3 w-3">
                  <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-red-400 opacity-75" />
                  <span className="relative inline-flex h-3 w-3 rounded-full bg-red-500 text-[8px] font-bold text-white items-center justify-center">
                    3
                  </span>
                </span>
              )}
            </button>

            {/* User Profile Pill */}
            {user && (
              <div className="hidden lg:flex items-center gap-2.5 rounded-lg border border-[#26313d] bg-[#121821] pl-2 pr-3 py-1 text-xs">
                <div className="flex h-6 w-6 items-center justify-center rounded-full bg-[#18212c] text-[10px] font-bold text-cyan-400 border border-cyan-500/30">
                  {user.name.charAt(0)}
                </div>
                <div className="space-y-0.2">
                  <div className="font-semibold text-[#f3f6f8] text-[11px] leading-none">{user.name}</div>
                  <div className="text-[9px] text-[#64717f] leading-none">{user.scope.label}</div>
                </div>
              </div>
            )}
          </div>
        </div>
      </header>

      {/* Global Search Modal */}
      <GlobalSearchModal
        isOpen={isSearchOpen}
        onClose={() => setIsSearchOpen(false)}
      />
    </>
  );
}
