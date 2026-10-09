import { Outlet } from "react-router-dom";
import { Header } from "./Header";
import { Sidebar } from "./Sidebar";

export function AppShell() {
  return (
    <div className="min-h-screen bg-[#0b0f14] text-[#f3f6f8] flex flex-col font-sans selection:bg-orange-500/20 selection:text-orange-200">
      <Header />
      <div className="flex min-h-[calc(100vh-4rem)] pt-16">
        <Sidebar />
        <main className="min-w-0 flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
