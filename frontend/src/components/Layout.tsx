import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { BarChart3, BookOpen, Building2, CalendarClock, CalendarDays, ClipboardList, DoorOpen, GraduationCap, LayoutDashboard, LogOut, Moon, Plus, Repeat, ScrollText, Settings, Sparkles, Sun, UserCog, Users, Timer } from "lucide-react";
import { useEffect, useState } from "react";
import { useAuth } from "../store";
import { Toasts } from "./ui";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/builder", label: "Timetable Builder", icon: CalendarDays },
  { to: "/departments", label: "Departments", icon: Building2 },
  { to: "/classes", label: "Classes", icon: GraduationCap },
  { to: "/subjects", label: "Subjects", icon: BookOpen },
  { to: "/faculty", label: "Faculty", icon: Users },
  { to: "/rooms", label: "Rooms", icon: DoorOpen },
  { to: "/periods", label: "Periods & Breaks", icon: Timer },
  { to: "/workload", label: "Workload", icon: BarChart3 },
  { to: "/substitutions", label: "Substitutions", icon: Repeat },
  { to: "/reports", label: "Reports", icon: ClipboardList },
  { to: "/assistant", label: "AI Assistant", icon: Sparkles, roles: ["admin", "coordinator"] },
  { to: "/users", label: "Users", icon: UserCog, roles: ["admin"] },
  { to: "/audit", label: "Audit Log", icon: ScrollText, roles: ["admin"] },
  { to: "/settings", label: "Settings", icon: Settings },
];

export default function Layout() {
  const { user, logout } = useAuth();
  const nav = useNavigate();
  const [dark, setDark] = useState(localStorage.getItem("tt_theme") === "dark");
  useEffect(() => { document.documentElement.dataset.theme = dark ? "dark" : "light"; localStorage.setItem("tt_theme", dark ? "dark" : "light"); }, [dark]);
  const canWrite = user && user.role !== "faculty";
  return (
    <div className="shell">
      <aside className="side">
        <div className="brand"><div className="lg"><CalendarClock size={20} /></div><div><b>Timetable &amp; Substitution</b><span>Management System</span></div></div>
        <div className="pill" style={{ justifyContent: "center", whiteSpace: "normal", textAlign: "center" }} title="Your private workspace">{user?.tenant_name}</div>
        <nav className="nav" aria-label="Main">
          {NAV.filter((n) => !n.roles || (user && n.roles.includes(user.role))).map((n) => (
            <NavLink key={n.to} to={n.to} end={n.end} className={({ isActive }) => (isActive ? "active" : "")}><n.icon size={18} />{n.label}</NavLink>
          ))}
        </nav>
        {canWrite && (
          <div className="quick">
            <h3>Quick Actions</h3>
            <button onClick={() => nav("/builder")}><Plus size={16} color="var(--pri)" />Create Timetable</button>
            <button onClick={() => nav("/substitutions")}><Repeat size={16} color="var(--ok)" />Add Substitution</button>
            <button onClick={() => nav("/assistant")}><Sparkles size={16} color="#7c3aed" />Ask the AI Assistant</button>
          </div>
        )}
        <div className="row" style={{ borderTop: "1px solid var(--line)", paddingTop: 12 }}>
          <div style={{ minWidth: 0 }}><div className="bold" style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{user?.name}</div><div className="mut sm" style={{ textTransform: "capitalize" }}>{user?.role}</div></div>
          <span className="sp" />
          <button className="btn ico sm" onClick={() => setDark(!dark)} aria-label="Toggle theme">{dark ? <Sun size={15} /> : <Moon size={15} />}</button>
          <button className="btn ico sm" onClick={logout} aria-label="Sign out"><LogOut size={15} /></button>
        </div>
      </aside>
      <main className="main"><Outlet /></main>
      <Toasts />
    </div>
  );
}
