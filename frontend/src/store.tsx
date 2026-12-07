import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api, getToken, setToken, setUnauthorizedHandler } from "./api";
import type { Snapshot, User } from "./types";
import { classLabel } from "./util";

interface AuthCtx { user: User | null; ready: boolean; login(email: string, password: string): Promise<void>; signup(organization: string, name: string, email: string, password: string): Promise<void>; reloadUser(): Promise<void>; logout(): void }
const Auth = createContext<AuthCtx>(null as any);
export const useAuth = () => useContext(Auth);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const logout = useCallback(() => { setToken(null); setUser(null); }, []);
  useEffect(() => {
    setUnauthorizedHandler(logout);
    if (!getToken()) { setReady(true); return; }
    api.get("/auth/me").then(setUser).catch(() => setToken(null)).finally(() => setReady(true));
  }, [logout]);
  const login = async (email: string, password: string) => {
    const r = await api.post("/auth/login", { email, password });
    setToken(r.access_token);
    setUser(r.user);
  };
  const signup = async (organization: string, name: string, email: string, password: string) => {
    const r = await api.post("/auth/signup", { organization, name, email, password });
    setToken(r.access_token);
    setUser(r.user);
  };
  const reloadUser = async () => setUser(await api.get("/auth/me"));
  return <Auth.Provider value={{ user, ready, login, signup, reloadUser, logout }}>{children}</Auth.Provider>;
}

const EMPTY: Snapshot = { departments: [], rooms: [], classes: [], subjects: [], faculty: [] };
export interface MasterCtx {
  data: Snapshot; loading: boolean; refresh(): Promise<Snapshot>;
  dept(id: number | null | undefined): string; deptName(id: number | null | undefined): string; faculty(id: number): { abbr: string; name: string } | undefined;
  subject(id: number | string): Snapshot["subjects"][number] | undefined; room(id: number | null | undefined): string; cls(id: number | string): string;
}
const Master = createContext<MasterCtx>(null as any);
export const useMaster = () => useContext(Master);

export function MasterProvider({ children }: { children: ReactNode }) {
  const [data, setData] = useState<Snapshot>(EMPTY);
  const [loading, setLoading] = useState(true);
  const ref = useRef(data);
  const refresh = useCallback(async () => {
    const s: Snapshot = await api.get("/academic/snapshot");
    ref.current = s;
    setData(s);
    setLoading(false);
    return s;
  }, []);
  useEffect(() => { refresh().catch(() => setLoading(false)); }, [refresh]);
  const value = useMemo<MasterCtx>(() => ({
    data, loading, refresh,
    dept: (id) => data.departments.find((d) => d.id === id)?.code ?? "—",
    deptName: (id) => data.departments.find((d) => d.id === id)?.name ?? "—",
    faculty: (id) => data.faculty.find((f) => f.id === Number(id)),
    subject: (id) => data.subjects.find((s) => s.id === Number(id)),
    room: (id) => data.rooms.find((r) => r.id === id)?.name ?? "—",
    cls: (id) => { const c = data.classes.find((x) => x.id === Number(id)); return c ? classLabel(c, data.departments) : "—"; },
  }), [data, loading, refresh]);
  return <Master.Provider value={value}>{children}</Master.Provider>;
}

// ---- tiny toast bus
type Toast = { id: number; kind: "ok" | "err"; text: string };
const listeners = new Set<(t: Toast) => void>();
let tid = 0;
export const toast = (text: string, kind: "ok" | "err" = "ok") => listeners.forEach((l) => l({ id: ++tid, kind, text }));
export const useToasts = () => {
  const [list, setList] = useState<Toast[]>([]);
  useEffect(() => {
    const l = (t: Toast) => { setList((x) => [...x, t]); setTimeout(() => setList((x) => x.filter((y) => y.id !== t.id)), 4200); };
    listeners.add(l);
    return () => { listeners.delete(l); };
  }, []);
  return list;
};
