import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../features/authentication/AuthContext";
import { type UserRole, ROLE_PRESETS } from "../types/user";
import { Flame, Shield, ArrowRight, Lock, CheckCircle2 } from "lucide-react";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [selectedRole, setSelectedRole] = useState<UserRole>("State");

  const handleLogin = (roleToUse: UserRole = selectedRole) => {
    login(roleToUse);
    navigate("/map");
  };

  return (
    <div className="min-h-screen bg-[#0b0f14] flex flex-col justify-center py-12 px-4 sm:px-6 lg:px-8 text-[#f3f6f8]">
      {/* Background radial glow */}
      <div className="fixed inset-0 pointer-events-none bg-[radial-gradient(ellipse_at_top,_var(--tw-gradient-stops))] from-orange-950/20 via-transparent to-transparent" />

      <div className="sm:mx-auto sm:w-full sm:max-w-xl z-10 text-center">
        <div className="inline-flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-amber-500 via-orange-500 to-red-600 shadow-xl shadow-orange-500/20 mb-4">
          <Flame size={32} className="text-white fill-white" />
        </div>
        <h2 className="text-3xl font-extrabold tracking-wider text-[#f3f6f8]">
          TRINETRA
        </h2>
        <p className="mt-1 text-sm font-medium tracking-widest text-[#9aa7b4] uppercase">
          Industrial Thermal Intelligence · National Platform
        </p>
        <p className="mt-2 text-xs text-[#64717f] max-w-md mx-auto">
          AI-enabled geospatial disaster-intelligence detecting and classifying industrial thermal anomalies across India.
        </p>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-2xl z-10">
        <div className="rounded-2xl border border-[#26313d] bg-[#121821]/90 p-8 shadow-2xl backdrop-blur-xl">
          <div className="flex items-center justify-between border-b border-[#26313d] pb-4 mb-6">
            <div className="flex items-center gap-2">
              <Shield size={18} className="text-cyan-400" />
              <span className="text-sm font-semibold uppercase tracking-wider text-[#f3f6f8]">
                Select Operational Role for Evaluation
              </span>
            </div>
            <span className="flex items-center gap-1.5 text-xs text-emerald-400">
              <Lock size={12} /> Secure Auth Active
            </span>
          </div>

          {/* Role selector cards grid */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mb-6">
            {(Object.keys(ROLE_PRESETS) as UserRole[]).map((rKey) => {
              const preset = ROLE_PRESETS[rKey];
              const isSelected = selectedRole === rKey;

              return (
                <button
                  key={rKey}
                  type="button"
                  onClick={() => setSelectedRole(rKey)}
                  className={`flex flex-col items-start p-3.5 rounded-xl border text-left transition-all relative ${
                    isSelected
                      ? "border-orange-500/80 bg-[#18212c] ring-1 ring-orange-500/50"
                      : "border-[#26313d] bg-[#0b0f14]/50 hover:border-[#3a4755] hover:bg-[#18212c]/40 text-[#9aa7b4]"
                  }`}
                >
                  <div className="flex items-center justify-between w-full mb-1">
                    <span className="text-xs font-bold text-[#f3f6f8]">{preset.badge}</span>
                    {isSelected ? (
                      <CheckCircle2 size={15} className="text-orange-400" />
                    ) : (
                      <span className="text-[10px] text-[#64717f] uppercase font-mono">{rKey}</span>
                    )}
                  </div>
                  <div className="text-[11px] text-cyan-400 font-medium">{preset.title}</div>
                  <div className="text-[10px] text-[#64717f] mt-1 line-clamp-2 leading-relaxed">
                    {preset.description}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Action button */}
          <button
            type="button"
            onClick={() => handleLogin(selectedRole)}
            className="w-full flex items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-orange-500 to-red-600 hover:from-orange-600 hover:to-red-700 px-5 py-3.5 text-sm font-bold text-white shadow-lg shadow-orange-500/20 transition-all hover:scale-[1.01] active:scale-[0.99]"
          >
            <span>Launch TRINETRA as {ROLE_PRESETS[selectedRole].badge}</span>
            <ArrowRight size={16} />
          </button>

          <div className="mt-6 border-t border-[#26313d] pt-4 flex items-center justify-between text-[11px] text-[#64717f]">
            <span>FastAPI JWT Authorization Contract</span>
            <span>Telangana Pilot Deployment</span>
          </div>
        </div>
      </div>
    </div>
  );
}
