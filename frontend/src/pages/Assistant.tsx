import { useEffect, useRef, useState } from "react";
import { Send, Sparkles } from "lucide-react";
import { api } from "../api";
import { toast, useMaster } from "../store";
import type { Page, Snapshot, TTDetail, TTMeta } from "../types";
import { Card, PageHead, Pill } from "../components/ui";
import { ROMAN } from "../util";

interface Msg { id: number; c: "u" | "a" | "s" | "e" | "q"; h: string; b?: [string, string][] }
interface Res { ok: boolean; msg: string; conflict?: boolean; fix?: () => Promise<Res> }
type Action = { t: string; [k: string]: any };
type Mode = "auto" | "ask" | "review";
const clean = (s: any) => String(s ?? "").toUpperCase().replace(/[^A-Z0-9]/g, "");
const norm = (s: any) => String(s ?? "").toLowerCase().replace(/[^a-z0-9]/g, "");
const EXAMPLES = ["Make a 5-day timetable with lunch after period 4", "Move Deep Learning II for AIML IV on Monday period 1 to Tuesday period 3", "Show JT's schedule", "Add a class CSE III section B and generate the timetable"];

export default function Assistant() {
  const m = useMaster();
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [mode, setMode] = useState<Mode>("ask");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [tokens, setTokens] = useState(0);
  const [status, setStatus] = useState<{ configured: boolean; model: string } | null>(null);
  const idc = useRef(0);
  const waits = useRef<Record<number, (v: string) => void>>({});
  const snap = useRef<Snapshot>(m.data);
  const chat = useRef<HTMLDivElement>(null);
  const needGen = useRef(false);
  const genDone = useRef(false);
  useEffect(() => { snap.current = m.data; }, [m.data]);
  useEffect(() => { api.get("/ai/status").then(setStatus).catch(() => setStatus({ configured: false, model: "" })); }, []);
  useEffect(() => { chat.current?.scrollTo(0, chat.current.scrollHeight); }, [msgs]);

  const push = (c: Msg["c"], h: string, b?: Msg["b"]) => { const id = ++idc.current; setMsgs((x) => [...x, { id, c, h, b }]); return id; };
  const choose = (h: string, b: [string, string][]) => new Promise<string>((res) => { const id = push("q", h, b); waits.current[id] = res; });
  const pick = (id: number, v: string) => { setMsgs((x) => x.map((y) => (y.id === id ? { ...y, b: undefined, h: `${y.h}<div class="mut sm">→ ${v}</div>` } : y))); waits.current[id]?.(v); delete waits.current[id]; };
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;");

  // ---------- resolvers (always read the latest master data)
  const S = () => snap.current;
  const rDept = (x: any) => S().departments.find((d) => norm(d.code) === norm(x) || norm(d.name) === norm(x));
  const rFac = (x: any) => S().faculty.find((f) => norm(f.abbr) === norm(x) || norm(f.name) === norm(x));
  const rSub = (x: any) => S().subjects.find((s) => norm(s.code) === norm(x) || norm(s.name) === norm(x));
  const clsLabel = (c: Snapshot["classes"][number]) => `${S().departments.find((d) => d.id === c.dept_id)?.code} ${ROMAN[c.year]}${c.section ? "-" + c.section : ""}`;
  const rCls = (x: any) => S().classes.find((c) => String(c.id) === String(x) || norm(clsLabel(c)) === norm(x));
  const refresh = async () => { snap.current = await m.refresh(); };
  const currentTT = async (): Promise<TTMeta | undefined> => { const r: Page<TTMeta> = await api.get("/schedule/timetables", { size: 50 }); return r.items.find((t) => t.status === "published") ?? r.items[0]; };
  const fail = (e: any): Res => ({ ok: false, msg: e.message ?? String(e) });
  const guard = async (f: () => Promise<Res>): Promise<Res> => { try { return await f(); } catch (e) { return fail(e); } };

  const widen = async (): Promise<number> => {
    let n = 0;
    for (const s of S().subjects) {
      if (s.faculty_ids.length < 2 && !s.joint) {
        const c = S().faculty.filter((f) => f.dept_id === s.dept_id && !s.faculty_ids.includes(f.id)).map((f) => ({ f, k: S().subjects.filter((x) => x.faculty_ids.includes(f.id)).length })).sort((a, b) => a.k - b.k).slice(0, 2);
        if (c.length) { await api.patch(`/academic/subjects/${s.id}`, { faculty_ids: [...s.faculty_ids, ...c.map((x) => x.f.id)] }); n += c.length; }
      }
    }
    await refresh();
    return n;
  };
  const runGen = (): Promise<Res> => guard(async () => {
    genDone.current = true; needGen.current = false;
    try { const r = await api.post("/schedule/timetables/generate", { name: `AI timetable ${new Date().toLocaleString()}`, time_limit: 20 }); return { ok: true, msg: `Timetable “${r.name}” generated${r.issues.length ? ` with ${r.issues.length} issue(s)` : ": no clashes, every period filled"}.` }; }
    catch (e: any) {
      return { ok: false, conflict: true, msg: e.message, fix: () => guard(async () => { const n = await widen(); if (!n) return { ok: false, msg: "No automatic fix found. Reduce weekly periods or add faculty, then try again." }; const r = await api.post("/schedule/timetables/generate", { name: "AI timetable (auto-fixed)", time_limit: 20 }); return { ok: true, msg: `Fixed: made ${n} more faculty eligible, then generated “${r.name}”.` }; }) };
    }
  });

  const apply = async (a: Action): Promise<Res> => guard(async (): Promise<Res> => {
    switch (a.t) {
      case "cfg": {
        const cur = await api.get("/schedule/config"); const s = a.set ?? {};
        const next: any = { ...cur }; ["start", "dur", "n", "fill", "note", "durs"].forEach((k) => { if (s[k] != null) next[k] = s[k]; });
        if (Array.isArray(s.days)) { const d = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].filter((x) => s.days.some((y: string) => String(y).slice(0, 3).toLowerCase() === x.toLowerCase())); if (d.length) next.days = d; }
        if (Array.isArray(s.breaks)) next.breaks = s.breaks.filter((b: any) => b?.name).map((b: any) => ({ name: String(b.name), after: +b.after, mins: +b.mins }));
        const put = (c: any) => api.put("/schedule/config", c);
        try { const r = await put(next); needGen.current = true; return { ok: true, msg: `Settings saved: ${r.days.join(" ")} · ${r.n} periods · closes ${r.closing}.` }; }
        catch (e: any) { return { ok: false, conflict: true, msg: e.message, fix: () => guard(async () => { next.breaks = (next.breaks ?? []).map((b: any) => ({ ...b, after: Math.min(Math.max(1, b.after || 1), next.n - 1), mins: Math.max(1, b.mins || 10) })); const r = await put(next); needGen.current = true; return { ok: true, msg: `Settings adjusted automatically and saved (closes ${r.closing}).` }; }) }; }
      }
      case "add_dept": { const code = clean(a.code), name = String(a.name ?? "").trim(); if (!code || !name) return { ok: false, msg: "A department needs a code and a name." }; if (rDept(code)) return { ok: true, msg: `${code} already exists.` }; await api.post("/academic/departments", { code, name }); await refresh(); return { ok: true, msg: `Added department ${code}.` }; }
      case "add_class": { const d = rDept(a.dept); if (!d) return { ok: false, msg: `Unknown department ${a.dept}.` }; await api.post("/academic/classes", { dept_id: d.id, year: +a.year || 1, section: a.sec ?? "" }); await refresh(); needGen.current = true; return { ok: true, msg: `Added class ${d.code} ${ROMAN[+a.year || 1]}${a.sec ? "-" + clean(a.sec) : ""}.` }; }
      case "add_fac": {
        const d = rDept(a.dept) ?? S().departments[0]; const abbr = clean(a.id || a.name); if (!abbr) return { ok: false, msg: "Faculty needs an ID." };
        if (rFac(abbr)) return { ok: true, msg: `${abbr} already exists.` };
        const f = await api.post("/academic/faculty", { abbr, name: a.name || abbr, dept_id: d?.id ?? null });
        for (const code of a.teaches ?? []) { const s = rSub(code); if (s) await api.patch(`/academic/subjects/${s.id}`, { faculty_ids: [...s.faculty_ids, f.id] }); }
        await refresh(); return { ok: true, msg: `Added faculty ${a.name || abbr}.` };
      }
      case "add_sub": {
        const d = rDept(a.dept); if (!d) return { ok: false, msg: `Unknown department ${a.dept}.` };
        const fac = (a.fac ?? []).map((x: string) => rFac(x)?.id).filter(Boolean); const ids = fac.length ? fac : S().faculty.filter((f) => f.dept_id === d.id).slice(0, 2).map((f) => f.id);
        const lab = a.type === "L"; await api.post("/academic/subjects", { code: clean(a.code), name: a.name, dept_id: d.id, year: +a.year || 1, type: lab ? "L" : "T", category: lab ? "L" : "T", hours: +a.hours || 3, credits: +a.cr || 3, joint: !!a.joint, faculty_ids: ids });
        await refresh(); needGen.current = true; return { ok: true, msg: `Added subject ${clean(a.code)}.` };
      }
      case "teach": { const s = rSub(a.sub); const ids = (a.fac ?? []).map((x: string) => rFac(x)?.id).filter(Boolean); if (!s) return { ok: false, msg: `Unknown subject ${a.sub}.` }; if (!ids.length) return { ok: false, msg: "No valid faculty given." }; await api.patch(`/academic/subjects/${s.id}`, { faculty_ids: ids }); await refresh(); needGen.current = true; return { ok: true, msg: `${s.code} is now taught by ${ids.map((i: number) => S().faculty.find((f) => f.id === i)?.abbr).join(", ")}.` }; }
      case "rename": {
        const nm = String(a.name ?? "").trim();
        if (a.kind === "dept") { const d = rDept(a.key); if (!d) return { ok: false, msg: "Unknown department." }; await api.patch(`/academic/departments/${d.id}`, { code: a.new_id || d.code, name: nm || d.name }); }
        else if (a.kind === "fac") { const f = rFac(a.key); if (!f) return { ok: false, msg: "Unknown faculty." }; await api.patch(`/academic/faculty/${f.id}`, { abbr: a.new_id || f.abbr, name: nm || f.name }); }
        else if (a.kind === "sub") { const s = rSub(a.key); if (!s) return { ok: false, msg: "Unknown subject." }; await api.patch(`/academic/subjects/${s.id}`, { code: a.new_id || s.code, name: nm || s.name }); }
        else if (a.kind === "class") { const c = rCls(a.key); if (!c) return { ok: false, msg: "Unknown class." }; await api.patch(`/academic/classes/${c.id}`, { section: a.new_id ?? c.section }); }
        else return { ok: false, msg: "Cannot rename that." };
        await refresh(); return { ok: true, msg: `Renamed ${a.kind} ${a.key}.` };
      }
      case "delete": {
        const map: Record<string, [any, string]> = { dept: [rDept(a.key), "departments"], fac: [rFac(a.key), "faculty"], sub: [rSub(a.key), "subjects"], class: [rCls(a.key), "classes"] };
        const [o, path] = map[a.kind] ?? []; if (!o) return { ok: false, msg: `Unknown ${a.kind} ${a.key}.` };
        await api.del(`/academic/${path}/${o.id}`); await refresh(); return { ok: true, msg: `Deleted ${a.kind} ${a.key}.` };
      }
      case "gen": return runGen();
      case "move": {
        const c = rCls(a.class); const tt = await currentTT(); if (!c) return { ok: false, msg: `Unknown class ${a.class}.` }; if (!tt) return { ok: false, msg: "There is no timetable yet - generate one first." };
        const cfg = await api.get("/schedule/config"); const di = (x: any) => cfg.days.findIndex((d: string) => d.toLowerCase() === String(x).slice(0, 3).toLowerCase());
        const body = { class_id: c.id, src: [di(a.from?.[0]), +a.from?.[1] - 1], dst: [di(a.to?.[0]), +a.to?.[1] - 1] };
        if (body.src[0] < 0 || body.dst[0] < 0) return { ok: false, msg: "That day is not a working day." };
        try { await api.post(`/schedule/timetables/${tt.id}/move`, body); return { ok: true, msg: `Moved ${clsLabel(c)}: ${a.from[0]} P${a.from[1]} → ${a.to[0]} P${a.to[1]}.` }; }
        catch (e: any) { return { ok: false, conflict: true, msg: e.message, fix: () => guard(async () => { const r = await api.post(`/schedule/timetables/${tt.id}/move`, { ...body, auto: true }); return { ok: true, msg: `Moved to the nearest valid slot: ${cfg.days[r.to[0]]} P${r.to[1] + 1}.` }; }) }; }
      }
      case "set": {
        const c = rCls(a.class); const tt = await currentTT(); if (!c || !tt) return { ok: false, msg: "Unknown class or no timetable yet." };
        const cfg = await api.get("/schedule/config"); const d = cfg.days.findIndex((x: string) => x.toLowerCase() === String(a.day).slice(0, 3).toLowerCase()); const p = +a.period - 1;
        const sub = String(a.subject).toUpperCase() === "FREE" ? null : rSub(a.subject); if (a.subject && String(a.subject).toUpperCase() !== "FREE" && !sub) return { ok: false, msg: `Unknown subject ${a.subject}.` };
        const put = (fac?: number[]) => api.put(`/schedule/timetables/${tt.id}/cell`, { class_id: c.id, day: d, period: p, subject_id: sub ? sub.id : "FREE", faculty_ids: fac });
        const want = sub && !sub.joint ? [rFac((a.fac ?? [])[0])?.id ?? sub.faculty_ids[0]] : undefined;
        try { await put(want); return { ok: true, msg: `${clsLabel(c)} ${a.day} P${a.period} = ${sub ? sub.code : "Free class"}.` }; }
        catch (e: any) { return { ok: false, conflict: true, msg: e.message, fix: () => guard(async () => { for (const f of sub?.faculty_ids ?? []) { try { await put([f]); return { ok: true, msg: `Set with ${S().faculty.find((x) => x.id === f)?.name} instead (the first choice was busy).` }; } catch { /* try next */ } } return { ok: false, msg: "No eligible faculty member is free then. Try another period." }; }) }; }
      }
      case "export": {
        const ids = (a.ids ?? []).map((x: string) => (a.kind === "faculty" ? rFac(x)?.id : rCls(x)?.id)).filter(Boolean).join(",");
        const tt = await currentTT(); if (!tt) return { ok: false, msg: "There is no timetable to export yet." };
        await api.download(`/report/export/${a.fmt === "xlsx" ? "xlsx" : "pdf"}`, { tid: tt.id, kind: a.kind === "faculty" ? "faculty" : "class", ids }, `timetable.${a.fmt === "xlsx" ? "xlsx" : "pdf"}`); return { ok: true, msg: "Export downloaded." };
      }
      case "show": {
        const tt = await currentTT(); if (!tt) return { ok: false, msg: "There is no timetable yet." };
        const d: TTDetail = await api.get(`/schedule/timetables/${tt.id}`); const days = d.config.days;
        if (a.kind === "fac") { const f = rFac(a.key); if (!f) return { ok: false, msg: "Unknown faculty." }; const L: string[] = []; Object.entries(d.tt).forEach(([cid, g]) => g.forEach((row, di) => row.forEach((cell, p) => { if (cell && cell.f.includes(String(f.id))) L.push(`${days[di]} P${p + 1} ${S().subjects.find((s) => String(s.id) === cell.s)?.code} (${clsLabel(S().classes.find((c) => String(c.id) === cid)!)})`); }))); return { ok: true, msg: `${f.name}: ${L.length} periods/week\n${L.slice(0, 30).join("\n")}` }; }
        const c = rCls(a.key); if (!c) return { ok: false, msg: "Unknown class." };
        return { ok: true, msg: `${clsLabel(c)}\n` + (d.tt[String(c.id)] ?? []).map((row, di) => `${days[di]}: ${row.map((x) => (!x ? "-" : x.s === "FREE" ? "Free" : S().subjects.find((s) => String(s.id) === x.s)?.code)).join(" | ")}`).join("\n") };
      }
      default: return { ok: false, msg: "Unsupported step skipped." };
    }
  });

  const describe = (a: Action) => ({ cfg: `Change settings: ${Object.keys(a.set ?? {}).join(", ")}`, add_dept: `Add department ${a.code}`, add_class: `Add class ${a.dept} year ${a.year} ${a.sec ?? ""}`, add_fac: `Add faculty ${a.name ?? a.id}`, add_sub: `Add subject ${a.code} ${a.name ?? ""}`, rename: `Rename ${a.kind} ${a.key}`, delete: `Delete ${a.kind} ${a.key}`, teach: `Set teachers of ${a.sub}`, gen: "Generate all timetables", move: `Move ${a.class}: ${a.from} → ${a.to}`, set: `Set ${a.class} ${a.day} P${a.period} = ${a.subject}`, export: `Export ${a.fmt} (${a.kind})`, show: `Show ${a.kind} ${a.key}` } as Record<string, string>)[a.t] ?? a.t;

  const send = async () => {
    const prompt = text.trim(); if (!prompt || busy) return;
    setBusy(true); setText(""); push("u", esc(prompt));
    try {
      await m.refresh().then((s) => (snap.current = s)); const cfg = await api.get("/schedule/config"); const D = S();
      const dc = (id: number | null) => D.departments.find((d) => d.id === id)?.code ?? "";
      const state = { cfg, DEPS: D.departments.map((d) => ({ code: d.code, name: d.name })), SECS: D.classes.map((c) => ({ id: clsLabel(c), dept: dc(c.dept_id), year: c.year })),
        F: D.faculty.map((f) => [f.abbr, f.name, dc(f.dept_id)]), S: D.subjects.map((s) => ({ c: s.code, n: s.name, dept: dc(s.dept_id), year: s.year, t: s.type, w: s.hours, f: s.faculty_ids.map((i) => D.faculty.find((f) => f.id === i)?.abbr) })) };
      const plan = await api.post("/ai/plan", { prompt, state });
      setTokens((t) => t + (plan.tokens ?? 0)); if (plan.say) push("a", esc(plan.say));
      const acts: Action[] = plan.actions ?? []; needGen.current = false; genDone.current = false; let stop = false;
      const handle = async (res: Res | null, a: Action): Promise<Res | null> => {
        if (res && !res.ok && res.conflict) {
          const c = mode === "auto" ? "auto" : await choose(`<b>Conflict:</b> ${esc(res.msg)}<br>How should I handle it?`, [["auto", "Fix automatically"], ["manual", "I will fix it manually"], ["cancel", "Cancel this step"]]);
          if (c === "auto" && res.fix) return res.fix();
          if (c === "manual") { push("s", "Go to the Timetable Builder to fix it by hand — it validates every change live."); stop = true; return null; }
          push("e", "Step cancelled."); return null;
        }
        return res;
      };
      for (let i = 0; i < acts.length && !stop; i++) {
        const a = acts[i];
        if (mode === "review") { const c = await choose(`<b>Step ${i + 1} of ${acts.length}</b><br>${esc(describe(a))}`, [["yes", "Apply"], ["skip", "Skip"], ["stop", "Stop"]]); if (c === "stop") break; if (c === "skip") continue; }
        const res = await handle(await apply(a), a);
        if (res) { push(res.ok ? "s" : "e", esc(res.msg)); if (mode === "review" && res.ok && i < acts.length - 1) { const c = await choose("Does this look right?", [["ok", "Continue"], ["stop", "Stop here"]]); if (c === "stop") stop = true; } }
      }
      if (needGen.current && !genDone.current && !stop) { const res = await handle(await runGen(), { t: "gen" }); if (res) push(res.ok ? "s" : "e", esc(res.msg)); }
      await refresh();
    } catch (e: any) { push("e", esc(e.message || "The assistant could not complete that request")); }
    setBusy(false);
  };

  return (
    <>
      <PageHead title="AI Assistant" sub="Describe what you need in plain words. It only handles timetable requests and uses the platform's own solver and validators, so replies stay short." />
      <Card>
        <div className="row wrap mb">
          <div className="tabs">{([["auto", "Auto"], ["ask", "Ask on conflict"], ["review", "Review every step"]] as const).map(([k, l]) => <button key={k} className={mode === k ? "on" : ""} onClick={() => setMode(k)}>{l}</button>)}</div><span className="sp" />
          {status && (status.configured ? <Pill kind="ok">● {status.model}</Pill> : <Pill kind="bad">No API key — run setup.bat</Pill>)}
        </div>
        <p className="mut sm mb">{{ auto: "Applies every step and fixes conflicts by itself.", ask: "Applies steps, but asks you when something conflicts: Fix automatically, Manual or Cancel.", review: "Shows each step first — you approve or skip every one." }[mode]}</p>
        <div className="chat" ref={chat} aria-live="polite">
          {msgs.length === 0 && <p className="mut">Try one of these:</p>}
          {msgs.map((x) => <div key={x.id} className={`msg ${x.c}`}><span dangerouslySetInnerHTML={{ __html: x.h }} />{x.b && <div className="row wrap" style={{ marginTop: 8 }}>{x.b.map(([v, l]) => <button key={v} className={`btn sm ${["auto", "yes", "ok"].includes(v) ? "pri" : ""}`} onClick={() => pick(x.id, v)}>{l}</button>)}</div>}</div>)}
        </div>
        <div className="row wrap" style={{ margin: "8px 0" }}>{EXAMPLES.map((e) => <button key={e} className="btn sm" style={{ borderStyle: "dashed", fontWeight: 500 }} onClick={() => setText(e)}>{e}</button>)}</div>
        <textarea rows={3} value={text} placeholder="e.g. Generate a 5-day timetable for AIML IV with lunch after period 4" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }} aria-label="Your request" />
        <div className="row" style={{ marginTop: 8 }}><span className="mut sm">{tokens} tokens used this session</span><span className="sp" /><button className="btn" onClick={() => setMsgs([])}>Clear</button><button className="btn pri" onClick={send} disabled={busy || !text.trim()}><Send size={15} />{busy ? "Working…" : "Send"}</button></div>
      </Card>
      <span hidden><Sparkles />{String(toast)}</span>
    </>
  );
}
