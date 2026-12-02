import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BookOpen, CheckCircle2, ChevronLeft, ChevronRight, Coffee, FlaskConical, MoreVertical, Send, ShieldCheck, Sparkles, XCircle } from "lucide-react";
import { api } from "../api";
import { toast, useAuth, useMaster } from "../store";
import type { Cell, Grid, Page, TTDetail, TTMeta } from "../types";
import { DAY_FULL, FREE, ROMAN, colorOf, layout, to12, today } from "../util";
import { Bar, Card, Confirm, Donut, Empty, Modal, Pill, Spinner } from "../components/ui";

type Mode = "class" | "faculty";
interface Block { p: number; span: number; cell: Cell | null }
const key = (d: number, p: number) => `${d}|${p}`;

export default function Builder() {
  const m = useMaster();
  const { user } = useAuth();
  const isFac = user?.role === "faculty";
  const [list, setList] = useState<TTMeta[]>([]);
  const [t, setT] = useState<TTDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [by, setBy] = useState<Mode>(isFac && user?.faculty_id ? "faculty" : "class");
  const [cid, setCid] = useState("");
  const [fid, setFid] = useState(user?.faculty_id ? String(user.faculty_id) : "");
  const [dept, setDept] = useState("");
  const [year, setYear] = useState("");
  const [view, setView] = useState<"timetable" | "workload" | "rooms">("timetable");
  const [day, setDay] = useState(0);
  const [hl, setHl] = useState("");
  const [busy, setBusy] = useState("");
  const [edit, setEdit] = useState<{ d: number; p: number } | null>(null);
  const [check, setCheck] = useState<string[] | null>(null);
  const [menu, setMenu] = useState(false);
  const [dlg, setDlg] = useState<"new" | "rename" | "delete" | null>(null);
  const [form, setForm] = useState({ name: "", academic_year: "", term: "" });
  const [subsToday, setSubsToday] = useState<any[]>([]);
  const drag = useRef<{ d: number; p: number } | { tray: number } | null>(null);
  const probe = useRef<Set<string>>(new Set());
  const [dnd, setDnd] = useState<Record<string, "ok" | "no">>({});

  const loadDetail = useCallback(async (id: number) => { setT(await api.get(`/schedule/timetables/${id}`)); }, []);
  const loadList = useCallback(async (select?: number) => {
    const r: Page<TTMeta> = await api.get("/schedule/timetables", { size: 100 });
    setList(r.items);
    const pick = select ?? t?.id ?? (r.items.find((x) => x.status === "published") ?? r.items[0])?.id;
    if (pick) await loadDetail(pick); else setT(null);
  }, [t?.id, loadDetail]);
  useEffect(() => { loadList().catch((e) => toast(e.message, "err")).finally(() => setLoading(false)); api.get("/schedule/substitutions", { date: today(), size: 5 }).then((r) => setSubsToday(r.items)).catch(() => {}); /* eslint-disable-next-line */ }, []);

  const classes = useMemo(() => m.data.classes.filter((c) => (!dept || c.dept_id === +dept) && (!year || c.year === +year)), [m.data.classes, dept, year]);
  useEffect(() => { if (!classes.some((c) => String(c.id) === cid)) setCid(classes[0] ? String(classes[0].id) : ""); }, [classes, cid]);
  useEffect(() => { if (!fid && m.data.faculty[0]) setFid(String(m.data.faculty[0].id)); }, [m.data.faculty, fid]);

  const canEdit = !isFac && t?.status === "draft";
  const cfg = t?.config;
  const lay = useMemo(() => (cfg ? layout(cfg) : null), [cfg]);
  const days = cfg?.days ?? [];
  const gp = useMemo(() => { const s = new Set<number>(); lay?.items.forEach((x, i) => { if (x.kind === "b" && i > 0) s.add(lay.items[i - 1].period); }); return s; }, [lay]);
  const isLab = (sid: string) => m.subject(sid)?.type === "L";

  /** The grid on screen: a class timetable, or (faculty view) every period that faculty member teaches, across classes. */
  const grid: Grid | null = useMemo(() => {
    if (!t || !cfg) return null;
    if (by === "class") return t.tt[cid] ?? null;
    const g: Grid = days.map(() => Array(cfg.n).fill(null));
    Object.entries(t.tt).forEach(([c, rows]) => rows.forEach((row, d) => row.forEach((cell, p) => { if (cell && cell.s !== FREE && cell.f.includes(fid)) g[d][p] = { ...cell, r: cell.r, f: [m.cls(c)] }; })));
    return g;
  }, [t, cfg, by, cid, fid, days, m]);

  const blocks = (row: (Cell | null)[]): Block[] => {
    const out: Block[] = [];
    for (let p = 0; p < row.length; p++) {
      const c = row[p];
      if (c && c.s !== FREE && isLab(c.s) && row[p + 1] && row[p + 1]!.s === c.s && !gp.has(p)) { out.push({ p, span: 2, cell: c }); p++; } else out.push({ p, span: 1, cell: c });
    }
    return out;
  };
  const blockAt = (row: (Cell | null)[], p: number) => blocks(row).find((b) => b.p <= p && p < b.p + b.span) ?? { p, span: 1, cell: row[p] };

  // ---------- mutations (the server validates everything and is the single source of truth)
  const revalidate = async (id: number) => { const v = await api.post(`/schedule/timetables/${id}/validate`); setT((x) => (x ? { ...x, issues: v.issues, bad: v.bad } : x)); };
  const applyRows = async (rows: Grid, rev: number) => { setT((x) => (x ? { ...x, rev, tt: { ...x.tt, [cid]: rows } } : x)); if (t) await revalidate(t.id); };
  const doMove = async (src: { d: number; p: number }, d: number, p: number) => {
    if (!t) return;
    try { const r = await api.post(`/schedule/timetables/${t.id}/move`, { class_id: +cid, src: [src.d, src.p], dst: [d, p], rev: t.rev }); await applyRows(r.rows, r.rev); toast("Moved"); }
    catch (e: any) { toast(e.message, "err"); }
  };
  const putCell = async (d: number, p: number, subject: number | null, faculty?: number[], room?: number | null) => {
    if (!t) return;
    await api.put(`/schedule/timetables/${t.id}/cell`, { class_id: +cid, day: d, period: p, subject_id: subject ?? "FREE", faculty_ids: faculty, room_id: room, rev: t.rev }).then(async (r) => { await applyRows(r.rows, r.rev); });
  };
  const run = async (name: string, f: () => Promise<void>) => { setBusy(name); try { await f(); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); } };
  const generate = (replace?: boolean) => run(replace ? "Auto-arranging with the solver…" : "Generating with the solver…", async () => {
    const r = await api.post("/schedule/timetables/generate", replace && t ? { replace_id: t.id, name: t.name } : { name: form.name || "New timetable", academic_year: form.academic_year, term: form.term });
    setDlg(null); await loadList(r.id); toast(r.issues?.length ? `Generated with ${r.issues.length} issue(s)` : "Timetable generated: no conflicts");
  });
  const blank = () => run("Creating…", async () => { const r = await api.post("/schedule/timetables", form); setDlg(null); await loadList(r.id); toast("Blank timetable created"); });
  const publish = () => run("Publishing…", async () => { await api.post(`/schedule/timetables/${t!.id}/${t!.status === "published" ? "unpublish" : "publish"}`); await loadList(t!.id); toast(t!.status === "published" ? "Unpublished" : "Published"); });
  const validate = () => run("Checking…", async () => { const v = await api.post(`/schedule/timetables/${t!.id}/validate`); setCheck(v.issues); setT((x) => (x ? { ...x, issues: v.issues, bad: v.bad } : x)); });
  const sync = () => run("Syncing…", async () => { await api.post(`/schedule/timetables/${t!.id}/sync`); await loadDetail(t!.id); toast("Classes synced"); });
  const rooms = () => run("Assigning rooms…", async () => { const r = await api.post(`/schedule/timetables/${t!.id}/assign-rooms`); await loadDetail(t!.id); toast(r.unplaced.length ? `${r.unplaced.length} periods have no free room` : "Rooms assigned"); });
  const clone = () => run("Cloning…", async () => { const r = await api.post(`/schedule/timetables/${t!.id}/clone`); await loadList(r.id); toast("Cloned as a draft"); });
  const rename = () => run("Saving…", async () => { await api.patch(`/schedule/timetables/${t!.id}`, { name: form.name }); setDlg(null); await loadList(t!.id); });
  const remove = () => run("Deleting…", async () => { await api.del(`/schedule/timetables/${t!.id}`); setDlg(null); setT(null); await loadList(); toast("Deleted"); });
  const exportPdf = (kind: "class" | "faculty", ids: string, fmt: "pdf" | "xlsx" = "pdf") => api.download(`/report/export/${fmt}`, { tid: t!.id, kind, ids }, `timetable-${kind}.${fmt}`).catch((e) => toast(e.message, "err"));

  // ---------- drag & drop
  const onDragStart = (e: React.DragEvent, d: number, p: number) => { const b = blockAt(grid![d], p); drag.current = { d, p: b.p }; probe.current = new Set(); setDnd({}); e.dataTransfer.setData("text/plain", "cell"); e.dataTransfer.effectAllowed = "move"; };
  const onDragOver = (e: React.DragEvent, d: number, p: number) => {
    const s = drag.current; if (!s || !t) return;
    e.preventDefault();
    const k = key(d, p);
    if ("tray" in s || probe.current.has(k)) return;
    probe.current.add(k);
    api.post(`/schedule/timetables/${t.id}/move`, { class_id: +cid, src: [s.d, s.p], dst: [d, p], dry_run: true }).then((r) => setDnd((o) => ({ ...o, [k]: r.ok ? "ok" : "no" }))).catch(() => setDnd((o) => ({ ...o, [k]: "no" })));
  };
  const onDrop = async (e: React.DragEvent, d: number, p: number) => {
    e.preventDefault(); const s = drag.current; drag.current = null; setDnd({});
    if (!s) return;
    if ("tray" in s) {
      const sb = m.subject(s.tray)!, at = blockAt(grid![d], p).p;
      let last = "";
      // joint subjects use their whole team; otherwise try every eligible teacher until one is free at that time
      for (const f of sb.joint ? [undefined] : sb.faculty_ids) {
        try { await putCell(d, at, s.tray, f === undefined ? undefined : [f]); toast(`${sb.name} placed`); return; } catch (x: any) { last = x.message; }
      }
      toast(last || "Could not place that lesson there", "err");
    }
    else await doMove(s, d, p);
  };

  // ---------- derived summaries
  const subs = useMemo(() => { const c = m.data.classes.find((x) => String(x.id) === cid); return c ? m.data.subjects.filter((s) => s.dept_id === c.dept_id && s.year === c.year) : []; }, [m.data, cid]);
  const flat = useMemo(() => (by === "class" && grid ? grid.flat().filter(Boolean) as Cell[] : []), [grid, by]);
  const remaining = subs.map((s) => ({ s, left: s.hours - flat.filter((c) => c.s === String(s.id)).length })).filter((x) => x.left > 0);
  const wl = { lectures: flat.filter((c) => c.s !== FREE && !isLab(c.s)).length, labs: flat.filter((c) => c.s !== FREE && isLab(c.s)).length, free: flat.filter((c) => c.s === FREE).length };
  const roomUse = useMemo(() => { const o: Record<number, number> = {}; if (t) Object.values(t.tt).forEach((g) => g.forEach((row) => row.forEach((c) => { if (c && c.r) o[c.r] = (o[c.r] ?? 0) + 1; }))); const cap = days.length * (cfg?.n ?? 1); return m.data.rooms.map((r) => ({ r, pct: Math.round((100 * (o[r.id] ?? 0)) / cap) })).sort((a, b) => b.pct - a.pct).slice(0, 5); }, [t, m.data.rooms, days, cfg]);
  const facCount = useMemo(() => { const o: Record<string, number> = {}; flat.forEach((c) => c.f.forEach((f) => (o[f] = (o[f] ?? 0) + 1))); return Object.entries(o).map(([f, n]) => ({ f, n, fac: m.faculty(+f) })).sort((a, b) => b.n - a.n); }, [flat, m]);
  const checks: [string, boolean][] = t ? [["Class Conflicts", !t.issues.some((i) => /weekly periods|unfilled|no timetable/.test(i))], ["Faculty Conflicts", !t.issues.some((i) => i.includes("double-booked"))], ["Room Conflicts", !t.issues.some((i) => i.includes("is used by"))], ["Workload Rules", !t.issues.some((i) => i.includes("limit"))]] : [];

  if (loading) return <div className="empty"><Spinner /></div>;
  const Header = (
    <div className="top">
      <div><h1>Timetable Builder</h1><p className="sub">Design, manage and publish academic timetables</p></div><span className="sp" />
      <div className="row wrap">
        <select style={{ width: "auto", minWidth: 230 }} value={t?.id ?? ""} onChange={(e) => loadDetail(+e.target.value)} aria-label="Timetable version" disabled={!list.length}>{!list.length && <option>No timetables yet</option>}{list.map((x) => <option key={x.id} value={x.id}>{x.name} — {x.status}</option>)}</select>
        {!isFac && <button className="btn" onClick={() => { setForm({ name: "", academic_year: "", term: "" }); setDlg("new"); }}><Sparkles size={15} />New timetable</button>}
        {!isFac && t && <button className="btn pri" onClick={publish} disabled={!!busy}><Send size={15} />{t.status === "published" ? "Unpublish" : "Publish Timetable"}</button>}
      </div>
    </div>
  );
  if (!t || !cfg || !lay) return <>{Header}<Card><Empty title="No timetable yet" text={isFac ? "No timetable has been published yet." : "Generate a timetable from your classes, subjects and faculty with the solver, or start with a blank one."} action={!isFac && <button className="btn pri" onClick={() => { setForm({ name: "Timetable 1", academic_year: "", term: "" }); setDlg("new"); }}>Create timetable</button>} /></Card>{dlg === "new" && NewModal()}</>;

  function NewModal() {
    return <Modal title="New timetable" onClose={() => setDlg(null)} footer={<><button className="btn" onClick={blank} disabled={!!busy}>Create blank</button><button className="btn pri" onClick={() => generate()} disabled={!!busy}><Sparkles size={15} />{busy || "Generate with solver"}</button></>}>
      <label className="f"><span className="t">Name</span><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Even Semester 2025-26" autoFocus /></label>
      <div className="fg"><label className="f"><span className="t">Academic year</span><input value={form.academic_year} onChange={(e) => setForm({ ...form, academic_year: e.target.value })} placeholder="2025-26" /></label><label className="f"><span className="t">Term</span><input value={form.term} onChange={(e) => setForm({ ...form, term: e.target.value })} placeholder="Even" /></label></div>
      <p className="mut sm">The solver uses your classes, subjects, faculty, rooms and the Periods &amp; Breaks settings. No faculty member, class or room is ever double-booked.</p></Modal>;
  }
  const curIdx = classes.findIndex((c) => String(c.id) === cid);
  const missing = t.issues.some((i) => i.includes("no timetable"));
  const unplaced: string[] = t.stats?.unplaced_rooms ?? [];
  const skip = new Set<string>();
  const dayBlocks = grid ? grid.map((row) => blocks(row)) : [];

  const renderCell = (d: number, p: number) => {
    const b = dayBlocks[d]?.find((x) => x.p === p);
    if (!b) return null;
    const c = b.cell, free = !c || c.s === FREE, k = key(d, p);
    if (b.span === 2) skip.add(key(d, p + 1));
    const sub = !free ? m.subject(c!.s) : undefined;
    const [bg, fg] = free ? ["", ""] : colorOf(c!.s);
    const names = !free ? (by === "faculty" ? c!.f.join(" · ") : c!.f.map((f) => m.faculty(+f)?.name ?? "?").join(" / ")) : "";
    const bad = by === "class" && (t.bad.includes(`${cid}|${d}|${p}`) || (b.span === 2 && t.bad.includes(`${cid}|${d}|${p + 1}`)));
    const dim = hl && (free || !c!.f.includes(hl)), on = hl && !free && c!.f.includes(hl);
    const ed = canEdit && by === "class";
    return (
      <td key={d} rowSpan={b.span}>
        <div className={`cellc ${free ? "free" : ""} ${bad ? "bad" : ""} ${dim ? "dim" : ""} ${on ? "hl" : ""} ${dnd[k] === "ok" ? "dok" : dnd[k] === "no" ? "dno" : ""} ${ed ? "" : "ro"}`}
          style={!free ? { background: bg, borderColor: fg, color: "var(--ink)" } : undefined} draggable={ed} tabIndex={0} role="button"
          aria-label={free ? "Free class" : `${sub?.name} ${names}`}
          onClick={() => ed && setEdit({ d, p })} onKeyDown={(e) => e.key === "Enter" && ed && setEdit({ d, p })}
          onDragStart={(e) => onDragStart(e, d, p)} onDragOver={(e) => ed && onDragOver(e, d, p)} onDragLeave={() => setDnd((o) => { const n = { ...o }; delete n[k]; return n; })} onDrop={(e) => ed && onDrop(e, d, p)} onDragEnd={() => { drag.current = null; setDnd({}); }}>
          {free ? "Free Class" : <><span className="ic" style={{ color: fg }}>{sub?.type === "L" ? <FlaskConical size={15} /> : <BookOpen size={15} />}</span><b>{sub?.name ?? "?"}</b><small>{names}</small><small>{by === "class" ? (c!.r ? m.room(c!.r) : "No room") : ""}</small></>}
        </div>
      </td>
    );
  };

  return (
    <>
      {Header}
      {missing && canEdit && <div className="card mb row" style={{ background: "var(--warn-s)" }}><span>Some classes have no timetable in this version.</span><span className="sp" /><button className="btn sm" onClick={sync}>Add missing classes</button></div>}
      {unplaced.length > 0 && <div className="card mb" style={{ background: "var(--warn-s)" }}><b>{unplaced.length} period(s) have no free room.</b> <span className="mut">Add rooms, or move those periods. {unplaced.slice(0, 2).join("; ")}</span></div>}
      <Card flush>
        <div className="row wrap" style={{ padding: 14, borderBottom: "1px solid var(--line)" }}>
          <span className="bold">View:</span><div className="tabs">{([["timetable", "Timetable"], ["workload", "Workload"], ["rooms", "Room View"]] as const).map(([k, l]) => <button key={k} className={view === k ? "on" : ""} onClick={() => setView(k)}>{l}</button>)}</div>
          {view !== "rooms" && <>
            {!isFac && <select style={{ width: "auto" }} value={by} onChange={(e) => setBy(e.target.value as Mode)} aria-label="Timetable for"><option value="class">By class</option><option value="faculty">By faculty</option></select>}
            {by === "class" ? <>
              <select style={{ width: "auto" }} value={dept} onChange={(e) => setDept(e.target.value)} aria-label="Department"><option value="">All departments</option>{m.data.departments.map((d) => <option key={d.id} value={d.id}>{d.code}</option>)}</select>
              <select style={{ width: "auto" }} value={year} onChange={(e) => setYear(e.target.value)} aria-label="Year"><option value="">All years</option>{[1, 2, 3, 4].map((y) => <option key={y} value={y}>Year {ROMAN[y]}</option>)}</select>
              <button className="btn ico" disabled={curIdx <= 0} onClick={() => setCid(String(classes[curIdx - 1].id))} aria-label="Previous class"><ChevronLeft size={16} /></button>
              <select style={{ width: "auto", minWidth: 150 }} value={cid} onChange={(e) => setCid(e.target.value)} aria-label="Class">{classes.map((c) => <option key={c.id} value={c.id}>{m.cls(c.id)}</option>)}</select>
              <button className="btn ico" disabled={curIdx >= classes.length - 1} onClick={() => setCid(String(classes[curIdx + 1].id))} aria-label="Next class"><ChevronRight size={16} /></button>
            </> : <select style={{ width: "auto", minWidth: 220 }} value={fid} onChange={(e) => setFid(e.target.value)} aria-label="Faculty" disabled={isFac}>{m.data.faculty.map((f) => <option key={f.id} value={f.id}>{f.name} ({f.abbr})</option>)}</select>}
            <select style={{ width: "auto" }} value={hl} onChange={(e) => setHl(e.target.value)} aria-label="Highlight faculty"><option value="">Highlight faculty…</option>{facCount.map((x) => <option key={x.f} value={x.f}>{x.fac?.name}</option>)}</select>
          </>}
          <span className="sp" />
          {!isFac && <><button className="btn" onClick={() => generate(true)} disabled={!canEdit || !!busy}><Sparkles size={15} />Auto Arrange</button>
            <button className="btn" onClick={validate} disabled={!!busy}><ShieldCheck size={15} />Check Conflicts</button>
            <div style={{ position: "relative" }}><button className="btn" onClick={() => setMenu(!menu)} aria-label="More"><MoreVertical size={15} />More</button>
              {menu && <div className="card" style={{ position: "absolute", right: 0, top: 42, zIndex: 20, width: 220, padding: 6 }} onClick={() => setMenu(false)}>
                {[["Export PDF (this class)", () => exportPdf(by, by === "class" ? cid : fid)], ["Export PDF (all classes)", () => exportPdf("class", "")], ["Export Excel (all classes)", () => exportPdf("class", "", "xlsx")], ["Re-assign rooms", rooms], ["Clone as draft", clone], ["Rename", () => { setForm({ ...form, name: t.name }); setDlg("rename"); }], ["Delete…", () => setDlg("delete")]].map(([l, f]) => <button key={l as string} className="btn" style={{ width: "100%", justifyContent: "flex-start", border: 0 }} onClick={f as any}>{l as string}</button>)}</div>}</div></>}
        </div>
        {busy && <div className="row" style={{ padding: 12, background: "var(--pri-s)" }}><Spinner /><b>{busy}</b></div>}
        {check && <div style={{ padding: 12, background: check.length ? "var(--bad-s)" : "var(--ok-s)" }}>{check.length ? <><b>{check.length} issue(s):</b><ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>{check.slice(0, 8).map((x) => <li key={x}>{x}</li>)}</ul></> : <b>✓ No conflicts found.</b>}<button className="btn sm" style={{ float: "right", marginTop: -22 }} onClick={() => setCheck(null)}>Dismiss</button></div>}
        {t.status === "published" && !isFac && <div style={{ padding: "8px 14px", background: "var(--ok-s)" }} className="sm"><b>Published</b> — read-only. Unpublish or clone it to make changes.</div>}

        {view === "timetable" && (grid ? (
          <div className="scroll" style={{ padding: 8 }}>
            <table className="tt"><thead><tr><th className="time">Time / Day</th>{days.map((d) => <th key={d}>{DAY_FULL[d]}</th>)}</tr></thead>
              <tbody>{lay.items.map((it, i) => it.kind === "b"
                ? <tr className="brk" key={i}><td colSpan={days.length + 1}><Coffee size={15} style={{ verticalAlign: -3, marginRight: 8 }} />{it.label}<small>{to12(it.s)} – {to12(it.e)}</small></td></tr>
                : <tr key={i}><td className="tcell"><b>{it.period + 1}</b><small>{to12(it.s)} – {to12(it.e)}</small></td>{days.map((_, d) => (skip.has(key(d, it.period)) ? null : renderCell(d, it.period)))}</tr>)}</tbody></table>
          </div>
        ) : <Empty title={by === "class" ? "This class has no timetable in this version" : "Select a faculty member"} text="Use “Add missing classes” or generate a new version." />)}

        {view === "workload" && <div className="scroll"><table className="tbl"><thead><tr><th>Faculty</th><th>Periods for this selection</th><th style={{ width: 240 }}>Share</th></tr></thead><tbody>{facCount.map((x) => <tr key={x.f}><td><b>{x.fac?.name}</b> <Pill kind="gray">{x.fac?.abbr}</Pill></td><td>{x.n}</td><td><Bar pct={(100 * x.n) / Math.max(1, flat.length)} /></td></tr>)}</tbody></table>{!facCount.length && <Empty title="No teaching periods" />}</div>}

        {view === "rooms" && (() => {
          const g = Object.entries(t.tt);
          return <div style={{ padding: 12 }}><div className="tabs mb">{days.map((d, i) => <button key={d} className={day === i ? "on" : ""} onClick={() => setDay(i)}>{d}</button>)}</div>
            <div className="scroll"><table className="tbl"><thead><tr><th>Room</th>{lay.items.filter((x) => x.kind === "p").map((x) => <th key={x.period}>P{x.label}<div style={{ textTransform: "none", fontWeight: 400 }}>{to12(x.s)}</div></th>)}</tr></thead>
              <tbody>{m.data.rooms.map((r) => <tr key={r.id}><td><b>{r.name}</b><div className="mut sm">{r.type}</div></td>{lay.items.filter((x) => x.kind === "p").map((x) => { const hit = g.map(([c, rows]) => ({ c, cell: rows[day]?.[x.period] })).find((h) => h.cell && h.cell.r === r.id); return <td key={x.period}>{hit ? <div className="cellc ro" style={{ background: colorOf(hit.cell!.s)[0], minHeight: 0, padding: "5px 8px" }}><b style={{ fontSize: 12 }}>{m.subject(hit.cell!.s)?.code}</b><small>{m.cls(hit.c)}</small></div> : <span className="mut">—</span>}</td>; })}</tr>)}</tbody></table></div></div>;
        })()}
      </Card>

      {view === "timetable" && by === "class" && canEdit && (
        <Card title="Unscheduled lessons" className="mt" right={<span className="mut sm">Drag a lesson onto a free period</span>}>
          {remaining.length ? remaining.map(({ s, left }) => { const [bg, fg] = colorOf(s.id); return <span key={s.id} className="chipt" draggable style={{ background: bg, borderColor: fg }} onDragStart={(e) => { drag.current = { tray: s.id }; e.dataTransfer.setData("text/plain", "tray"); }} onDragEnd={() => { drag.current = null; setDnd({}); }}>{s.type === "L" ? <FlaskConical size={14} /> : <BookOpen size={14} />}{s.name}<Pill kind="gray">{left} left</Pill></span>; }) : <div className="row" style={{ color: "var(--ok)" }}><CheckCircle2 size={18} /><b>All lessons are scheduled</b></div>}
        </Card>
      )}

      <div className="grid g4 mt">
        <Card title="Workload Summary"><div className="row"><Donut total={flat.length} label="Periods" parts={[{ v: wl.lectures, c: "#2563eb" }, { v: wl.labs, c: "#14b8a6" }, { v: wl.free, c: "#f59e0b" }]} />
          <div className="grid" style={{ gap: 6 }}>{[["Lectures", wl.lectures, "#2563eb"], ["Labs", wl.labs, "#14b8a6"], ["Free", wl.free, "#f59e0b"]].map(([l, v, c]) => <div key={l as string} className="row sm"><i style={{ width: 9, height: 9, borderRadius: 9, background: c as string }} />{l}<span className="sp" /><b>{v}</b></div>)}</div></div></Card>
        <Card title="Room Utilization" right={<span className="mut sm">This week</span>}>{roomUse.map(({ r, pct }) => <div key={r.id} style={{ marginBottom: 9 }}><div className="row sm"><span>{r.name}</span><span className="sp" /><b>{pct}%</b></div><Bar pct={pct} /></div>)}{!roomUse.length && <p className="mut">No rooms defined.</p>}</Card>
        <Card title="Substitutions Today">{subsToday.length ? subsToday.map((s) => <div key={s.id} className="sm" style={{ padding: "6px 0", borderBottom: "1px solid var(--line)" }}><b>{m.faculty(s.substitute_faculty_id)?.name}</b> · P{s.period}<div className="mut">for {m.faculty(s.original_faculty_id)?.name} · {m.cls(s.class_id)}</div></div>) : <p className="mut">No substitutions today.</p>}</Card>
        <Card title="Timetable Status" right={<Pill kind={t.status === "published" ? "ok" : "warn"}>{t.status}</Pill>}>
          <p className="bold mb" style={{ color: t.issues.length ? "var(--bad)" : "var(--ok)" }}>{t.issues.length ? `${t.issues.length} issue(s) found` : "No Conflicts Found"}</p>
          {checks.map(([l, ok]) => <div key={l} className="row sm" style={{ marginBottom: 6 }}>{ok ? <CheckCircle2 size={16} color="var(--ok)" /> : <XCircle size={16} color="var(--bad)" />}{l}</div>)}</Card>
      </div>

      {edit && grid && <EditCell d={edit.d} p={edit.p} onClose={() => setEdit(null)} />}
      {dlg === "new" && NewModal()}
      {dlg === "rename" && <Modal title="Rename timetable" onClose={() => setDlg(null)} footer={<><button className="btn" onClick={() => setDlg(null)}>Cancel</button><button className="btn pri" onClick={rename}>Save</button></>}><label className="f"><span className="t">Name</span><input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} autoFocus /></label></Modal>}
      {dlg === "delete" && <Confirm text={`Delete “${t.name}”? Published timetables cannot be deleted.`} onNo={() => setDlg(null)} onYes={remove} />}
    </>
  );

  function EditCell({ d, p, onClose }: { d: number; p: number; onClose(): void }) {
    const b = blockAt(grid![d], p);
    const cur = b.cell && b.cell.s !== FREE ? b.cell : null;
    const [sid, setSid] = useState<string>(cur ? cur.s : "");
    const [fac, setFac] = useState<string>(cur?.f[0] ?? "");
    const [room, setRoom] = useState<string>(cur?.r ? String(cur.r) : "");
    const [err, setErr] = useState("");
    const [saving, setSaving] = useState(false);
    const sb = sid ? m.subject(sid) : undefined;
    useEffect(() => { if (sb && !sb.joint && !sb.faculty_ids.map(String).includes(fac)) setFac(String(sb.faculty_ids[0] ?? "")); }, [sid]); // eslint-disable-line
    const save = async () => { setSaving(true); setErr(""); try { await putCell(d, b.p, sb ? sb.id : null, sb && !sb.joint ? [+fac] : undefined, room ? +room : undefined); toast("Saved"); onClose(); } catch (e: any) { setErr(e.message); setSaving(false); } };
    return (
      <Modal title={`${DAY_FULL[days[d]]} · Period ${b.p + 1}${b.span > 1 ? "–" + (b.p + 2) : ""}`} onClose={onClose} footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn pri" onClick={save} disabled={saving}>{saving ? "Saving…" : "Save"}</button></>}>
        <p className="mut mb">{m.cls(cid)}</p>
        <label className="f"><span className="t">Subject</span><select value={sid} onChange={(e) => setSid(e.target.value)}><option value="">— Free class —</option>{subs.map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name}{s.type === "L" ? " (lab)" : ""}</option>)}</select></label>
        {sb && <label className="f"><span className="t">Faculty</span>{sb.joint ? <div className="pill ok">{sb.faculty_ids.map((f) => m.faculty(f)?.abbr).join(" + ")} (joint)</div> : <select value={fac} onChange={(e) => setFac(e.target.value)}>{sb.faculty_ids.map((f) => <option key={f} value={f}>{m.faculty(f)?.name}</option>)}</select>}</label>}
        {sb && <label className="f"><span className="t">Room</span><select value={room} onChange={(e) => setRoom(e.target.value)}><option value="">Automatic</option>{m.data.rooms.filter((r) => (r.type === "lab") === (sb.type === "L")).map((r) => <option key={r.id} value={r.id}>{r.name} ({r.capacity})</option>)}</select></label>}
        {err && <div className="pill bad" style={{ whiteSpace: "normal", display: "flex" }} role="alert">{err}</div>}
      </Modal>
    );
  }
}
