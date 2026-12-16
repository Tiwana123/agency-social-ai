import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import { api, ApiError } from "../api/client";
import type { Admin } from "../types";

interface LoginResult {
  mfaRequired?: boolean;
  mfaToken?: string;
  mfaSetupRequired?: boolean;
}

interface AuthContextValue {
  admin: Admin | null;
  loading: boolean;
  login: (email: string, password: string) => Promise<LoginResult>;
  verifyMfa: (mfaToken: string, code: string) => Promise<void>;
  logout: () => Promise<void>;
  refresh: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [admin, setAdmin] = useState<Admin | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      const me = await api<Admin>("/api/auth/me");
      setAdmin(me);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setAdmin(null);
      } else {
        setAdmin(null);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const login = async (email: string, password: string): Promise<LoginResult> => {
    const session = await api<{
      admin?: Admin;
      mfa_required?: boolean;
      mfa_token?: string;
      mfa_enabled?: boolean;
      message?: string;
    }>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    if (session.mfa_required && session.mfa_token) {
      return { mfaRequired: true, mfaToken: session.mfa_token };
    }
    if (session.admin) {
      setAdmin(session.admin);
      return {
        mfaSetupRequired: Boolean(session.mfa_required && !session.mfa_enabled),
      };
    }
    throw new Error("Unexpected login response");
  };

  const verifyMfa = async (mfaToken: string, code: string) => {
    const session = await api<{ admin: Admin }>("/api/auth/mfa/verify", {
      method: "POST",
      body: JSON.stringify({ mfa_token: mfaToken, code }),
    });
    setAdmin(session.admin);
  };

  const logout = async () => {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } finally {
      setAdmin(null);
    }
  };

  return (
    <AuthContext.Provider value={{ admin, loading, login, verifyMfa, logout, refresh }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}
