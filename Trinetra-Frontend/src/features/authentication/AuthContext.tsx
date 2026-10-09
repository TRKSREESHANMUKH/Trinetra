/* eslint-disable react-refresh/only-export-components */
import { createContext, useContext, useState, useEffect, type ReactNode } from "react";
import { type UserProfile, type UserRole, type RoleScope, ROLE_PRESETS } from "../../types/user";

interface AuthContextType {
  user: UserProfile | null;
  isAuthenticated: boolean;
  login: (role?: UserRole) => void;
  logout: () => void;
  switchRole: (role: UserRole) => void;
  setScope: (scope: RoleScope) => void;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(() => {
    const saved = localStorage.getItem("trinetra_user");
    if (saved) {
      try {
        return JSON.parse(saved);
      } catch {
        // fallback
      }
    }
    const defaultPreset = ROLE_PRESETS.National;
    return {
      id: "USR-001",
      name: "Shri A. Sharma",
      email: "a.sharma@trinetra.gov.in",
      role: defaultPreset.role,
      scope: defaultPreset.scope,
      organization: defaultPreset.organization,
    };
  });

  useEffect(() => {
    if (user) {
      localStorage.setItem("trinetra_user", JSON.stringify(user));
    } else {
      localStorage.removeItem("trinetra_user");
    }
  }, [user]);

  const login = (role: UserRole = "National") => {
    const preset = ROLE_PRESETS[role];
    setUser({
      id: `USR-${role.toUpperCase().slice(0, 3)}-01`,
      name: role === "National" ? "Shri A. Sharma" : role === "District" ? "Smt. K. Priyanka, IAS" : "Dr. Rajeshwar Rao",
      email: `${role.toLowerCase()}@trinetra.gov.in`,
      role: preset.role,
      scope: preset.scope,
      organization: preset.organization,
    });
  };

  const logout = () => {
    setUser(null);
  };

  const switchRole = (role: UserRole) => {
    const preset = ROLE_PRESETS[role];
    setUser((prev) => {
      if (!prev) return null;
      return {
        ...prev,
        role: preset.role,
        scope: preset.scope,
        organization: preset.organization,
      };
    });
  };

  const setScope = (newScope: RoleScope) => {
    setUser((prev) => (prev ? { ...prev, scope: newScope } : null));
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        isAuthenticated: !!user,
        login,
        logout,
        switchRole,
        setScope,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return context;
}
