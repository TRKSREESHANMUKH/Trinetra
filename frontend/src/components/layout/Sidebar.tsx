import { useState } from "react";
import { NavLink } from "react-router-dom";
import { Map, BarChart3, AlertTriangle, ChevronLeft, ChevronRight, Compass } from "lucide-react";
import { useAuth } from "../../features/authentication/AuthContext";

const navItems = [
  {
    name: "Live Map",
    path: "/map",
    icon: Map,
    badge: "38",
    badgeColor: "bg-orange-500/10 text-orange-400 border border-orange-500/20",
  },
  {
    name: "Dashboard",
    path: "/dashboard",
    icon: BarChart3,
    badge: null,
    badgeColor: null,
  },
  {
    name: "Alerts",
    path: "/alerts",
    icon: AlertTriangle,
    badge: "14",
    badgeColor: "bg-red-500/10 text-red-400 border border-red-500/20",
  },
];

export function Sidebar() {
  const [collapsed, setCollapsed] = useState(false);
  const { user } = useAuth();

  return (
    <aside
      className={`relative z-30 flex shrink-0 flex-col border-r border-[#26313d] bg-[#0b0f14] transition-all duration-200 ${
        collapsed ? "w-16" : "w-56"
      }`}
    >
      {/* Navigation Links */}
      <nav className="flex-1 p-3 space-y-1.5">
        <div className="mb-2 px-2 flex items-center justify-between">
          {!collapsed && (
            <span className="text-[10px] font-semibold uppercase tracking-wider text-[#64717f]">
              Core Workspaces
            </span>
          )}
          <button
            type="button"
            onClick={() => setCollapsed(!collapsed)}
            className="rounded p-1 text-[#64717f] hover:bg-[#18212c] hover:text-[#f3f6f8] transition ml-auto"
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <ChevronRight size={14} /> : <ChevronLeft size={14} />}
          </button>
        </div>

        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <NavLink
              key={item.path}
              to={item.path}
              className={({ isActive }) =>
                `group flex items-center gap-3 rounded-lg px-3 py-2.5 text-xs font-medium transition-all ${
                  isActive
                    ? "bg-[#18212c] text-[#f3f6f8] shadow-sm border border-[#26313d]"
                    : "text-[#9aa7b4] hover:bg-[#121821] hover:text-[#f3f6f8]"
                } ${collapsed ? "justify-center px-0" : ""}`
              }
              title={collapsed ? item.name : undefined}
            >
              <Icon size={18} className="shrink-0 group-hover:scale-110 transition-transform" />
              {!collapsed && (
                <div className="flex flex-1 items-center justify-between">
                  <span>{item.name}</span>
                  {item.badge && (
                    <span className={`rounded px-1.5 py-0.2 text-[10px] font-bold ${item.badgeColor}`}>
                      {item.badge}
                    </span>
                  )}
                </div>
              )}
            </NavLink>
          );
        })}
      </nav>

      {/* Bottom Section: Scope & Health */}
      <div className="border-t border-[#26313d] p-3 space-y-3 bg-[#0b0f14]/60">
        {!collapsed ? (
          <>
            {/* Scope Indicator */}
            <div className="rounded-lg border border-[#26313d] bg-[#121821] p-2.5">
              <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-[#64717f]">
                <Compass size={12} className="text-cyan-400" />
                <span>Active Scope</span>
              </div>
              <div className="mt-1 text-xs font-bold text-[#f3f6f8] truncate">
                {user?.scope.label || "Telangana Operations"}
              </div>
              <div className="mt-0.5 text-[10px] text-[#9aa7b4]">
                {user?.role} Level Access
              </div>
            </div>

            {/* System Status Pill */}
            <div className="flex items-center justify-between px-1 text-[11px] text-[#9aa7b4]">
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-emerald-500" />
                <span>Online</span>
              </div>
              <span className="text-[10px] text-[#64717f]">24h feed</span>
            </div>
          </>
        ) : (
          <div className="flex flex-col items-center gap-2 py-1" title={user?.scope.label || "Telangana"}>
            <Compass size={16} className="text-cyan-400" />
            <span className="h-2 w-2 rounded-full bg-emerald-500" title="Online" />
          </div>
        )}
      </div>
    </aside>
  );
}
