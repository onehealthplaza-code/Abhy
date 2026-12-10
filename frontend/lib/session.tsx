"use client";
import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "./api";
import type { Session } from "./types";

type Ctx = { session: Session | null; loading: boolean; refresh: () => Promise<void>; logout: () => Promise<void>; can: (p: string) => boolean };
const SessionCtx = createContext<Ctx>({ session: null, loading: true, refresh: async () => {}, logout: async () => {}, can: () => false });

export function SessionProvider({ children }: { children: React.ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const refresh = useCallback(async () => {
    try { setSession(await api<Session | null>("/api/auth/session")); } catch { setSession(null); } finally { setLoading(false); }
  }, []);
  const logout = useCallback(async () => { await api("/api/auth/logout", { method: "POST" }); setSession(null); }, []);
  useEffect(() => { refresh(); }, [refresh]);
  const can = useCallback((p: string) => !!session?.permissions.includes(p), [session]);
  return <SessionCtx.Provider value={{ session, loading, refresh, logout, can }}>{children}</SessionCtx.Provider>;
}
export const useSession = () => useContext(SessionCtx);
