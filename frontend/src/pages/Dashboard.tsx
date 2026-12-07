import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookOpen, Building2, CheckCircle2, DoorOpen, GraduationCap, Users, XCircle } from "lucide-react";
import { api } from "../api";
import { toast, useAuth, useMaster } from "../store";
import { Bar, Card, Donut, Empty, PageHead, Pill, Spinner } from "../components/ui";
import { fmtDate, fmtTime } from "../util";

interface Dash {
  counts: Record<string, number>; timetable: { id: number; name: string; status: string; issues: number; updated_at: string } | null;
  workload: { lectures: number; labs: number; free: number; total: number }; rooms: { id: number; name: string; pct: number }[];
  faculty: { id: number; name: string; periods: number; max_week: number }[]; substitutions: any[]; checks: Record<string, boolean>;
}

export default function Dashboard() {
  const nav = useNavigate();
  const { user } = useAuth();
  const m = useMaster();
  const [d, setD] = useState<Dash | null>(null);
  const [err, setErr] = useState("");
  const [log, setLog] = useState<any[]>([]);
  const [loadingDemo, setLoadingDemo] = useState(false);
  useEffect(() => {
    api.get("/report/dashboard").then(setD).catch((e) => setErr(e.message));
    if (user?.role === "admin") api.get("/auth/audit", { size: 6 }).then((r) => setLog(r.items)).catch(() => {});
  }, [user]);
  if (err) return <Empty title="Dashboard unavailable" text={err} />;
  if (!d) return <div className="empty"><Spinner /></div>;
  const c = d.counts;
  const stats = [["Departments", c.departments, Building2, "var(--pri-s)", "var(--pri)", "/departments"], ["Classes", c.classes, GraduationCap, "var(--ok-s)", "var(--ok)", "/classes"], ["Faculty", c.faculty, Users, "var(--warn-s)", "var(--warn)", "/faculty"], ["Subjects", c.subjects, BookOpen, "#f1eaff", "#7c3aed", "/subjects"], ["Rooms", c.rooms, DoorOpen, "var(--bad-s)", "var(--bad)", "/rooms"]] as const;
  const w = d.workload, pct = (v: number) => (w.total ? Math.round((100 * v) / w.total) : 0);
  const checks: [string, boolean][] = [["Class conflicts", d.checks.class], ["Faculty conflicts", d.checks.faculty], ["Room conflicts", d.checks.room], ["Workload rules", d.checks.workload]];
  return (
    <>
      <PageHead title="Dashboard" sub={`Welcome back, ${user?.name}. Here is your timetable overview.`}>
        {user?.role !== "faculty" && <button className="btn pri" onClick={() => nav("/builder")}>Open Timetable Builder</button>}
      </PageHead>
      <div className="grid g5 mb">
        {stats.map(([l, v, I, bg, fg, to]) => (
          <div key={l} className="card stat" style={{ cursor: "pointer" }} onClick={() => nav(to)}>
            <div className="row"><span className="l">{l}</span><span className="sp" /><div className="i" style={{ background: bg, color: fg }}><I size={18} /></div></div><div className="v">{v}</div>
          </div>
        ))}
      </div>
      {!d.timetable ? <Card>{c.departments === 0 && user?.role === "admin" ? (
        <Empty title="Welcome — your workspace is empty" text="This workspace is private to you. Start with a ready-made sample college (5 departments, 40 faculty, 90 subjects, 15 classes, 26 rooms) to explore everything, or enter your own data from scratch."
          action={<div className="row wrap" style={{ justifyContent: "center" }}>
            <button className="btn pri" disabled={loadingDemo} onClick={async () => { setLoadingDemo(true); try { await api.post("/academic/demo-data"); await m.refresh(); setD(await api.get("/report/dashboard")); toast("Sample college loaded — now open the Timetable Builder and generate a timetable"); } catch (e: any) { toast(e.message, "err"); } finally { setLoadingDemo(false); } }}>{loadingDemo ? "Loading…" : "Load sample college"}</button>
            <button className="btn" onClick={() => nav("/departments")}>Start from scratch</button><button className="btn" onClick={() => nav("/assistant")}>Ask the AI Assistant</button></div>} />
      ) : <Empty title="No timetable yet" text="Create one in the Timetable Builder with the solver." action={user?.role !== "faculty" && <button className="btn pri" onClick={() => nav("/builder")}>Create timetable</button>} />}</Card> : (
        <>
          <div className="grid g3 mb">
            <Card title="Workload Summary" right={<span className="mut sm">{d.timetable.name}</span>}>
              <div className="row"><Donut total={w.total} label="Periods/week" parts={[{ v: w.lectures, c: "#2563eb" }, { v: w.labs, c: "#14b8a6" }, { v: w.free, c: "#f59e0b" }]} />
                <div className="grid" style={{ gap: 8 }}>{[["Lectures", w.lectures, "#2563eb"], ["Labs", w.labs, "#14b8a6"], ["Free classes", w.free, "#f59e0b"]].map(([l, v, col]) => <div key={l as string} className="row sm"><i style={{ width: 9, height: 9, borderRadius: 9, background: col as string }} /><span>{l}</span><span className="sp" /><b>{pct(v as number)}%</b></div>)}</div></div>
            </Card>
            <Card title="Room Utilization" right={<button className="btn sm" onClick={() => nav("/workload")}>All rooms</button>}>
              {d.rooms.slice(0, 5).map((r) => <div key={r.id} style={{ marginBottom: 10 }}><div className="row sm"><span>{r.name}</span><span className="sp" /><b>{r.pct}%</b></div><Bar pct={r.pct} /></div>)}{!d.rooms.length && <p className="mut">No rooms defined.</p>}
            </Card>
            <Card title="Timetable Status" right={<Pill kind={d.timetable.status === "published" ? "ok" : "warn"}>{d.timetable.status}</Pill>}>
              <p className="bold" style={{ color: d.timetable.issues ? "var(--bad)" : "var(--ok)" }}>{d.timetable.issues ? `${d.timetable.issues} issue(s) found` : "No Conflicts Found"}</p>
              <p className="mut sm mb">{d.timetable.name} · updated {fmtTime(d.timetable.updated_at)}</p>
              {checks.map(([l, ok]) => <div key={l} className="row sm" style={{ marginBottom: 7 }}>{ok ? <CheckCircle2 size={17} color="var(--ok)" /> : <XCircle size={17} color="var(--bad)" />}<span>{l}</span></div>)}
            </Card>
          </div>
          <div className="grid g2 mb">
            <Card title="Busiest Faculty" right={<button className="btn sm" onClick={() => nav("/workload")}>Workload</button>}>
              {d.faculty.slice(0, 6).map((f) => <div key={f.id} style={{ marginBottom: 10 }}><div className="row sm"><span>{f.name}</span><span className="sp" /><b>{f.periods}/{f.max_week}</b></div><Bar pct={(100 * f.periods) / f.max_week} /></div>)}
            </Card>
            <Card title="Substitutions Today" right={<button className="btn sm" onClick={() => nav("/substitutions")}>View all</button>}>
              {d.substitutions.length ? d.substitutions.map((s) => <div key={s.id} className="row sm" style={{ padding: "8px 0", borderBottom: "1px solid var(--line)" }}><div><b>{s.substitute}</b><div className="mut">covers {s.original} · {m.cls(s.class_id)} · P{s.period}</div></div><span className="sp" /><Pill kind={s.status === "approved" ? "ok" : "warn"}>{s.status}</Pill></div>) : <p className="mut">No substitutions scheduled for today ({fmtDate(new Date().toISOString())}).</p>}
            </Card>
          </div>
        </>
      )}
      {log.length > 0 && <Card title="Recent Activity" right={<button className="btn sm" onClick={() => nav("/audit")}>Audit log</button>}>
        {log.map((a) => <div key={a.id} className="row sm" style={{ padding: "7px 0", borderBottom: "1px solid var(--line)" }}><Pill kind="gray">{a.service}</Pill><span><b>{a.user_name}</b> {a.action}d {a.entity} {a.detail}</span><span className="sp" /><span className="mut">{fmtTime(a.ts)}</span></div>)}</Card>}
    </>
  );
}
