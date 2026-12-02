import { useEffect, useMemo, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { toast, useAuth } from "../store";
import type { Config } from "../types";
import { ALL_DAYS, hhmm, layout, to12 } from "../util";
import { Card, PageHead, Pill, Spinner } from "../components/ui";

export default function Periods() {
  const { user } = useAuth();
  const [cfg, setCfg] = useState<Config | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => { api.get("/schedule/config").then(setCfg).catch((e) => setErr(e.message)); }, []);
  const lay = useMemo(() => (cfg ? layout(cfg) : null), [cfg]);
  if (!cfg || !lay) return <div className="empty">{err || <Spinner />}</div>;
  const can = user?.role !== "faculty";
  const set = (p: Partial<Config>) => setCfg({ ...cfg, ...p });
  const setCol = (k: string, v: string) => set({ college: { ...cfg.college, [k]: v } });
  const total = lay.items.length ? Math.max(1, lay.items[lay.items.length - 1].e - lay.items[0].s) : 1;
  const bad = lay.warnings.length > 0 || cfg.days.length === 0;
  const save = async () => {
    setBusy(true); setErr("");
    try { const r = await api.put("/schedule/config", { start: cfg.start, dur: cfg.dur, durs: cfg.durs, n: cfg.n, days: cfg.days, fill: cfg.fill, autoEnd: cfg.autoEnd, end: cfg.end, note: cfg.note, breaks: cfg.breaks, college: cfg.college }); setCfg(r); toast("Periods & breaks saved"); }
    catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <>
      <PageHead title="Periods & Breaks" sub="Set the start time, periods and breaks. Every time, including the closing time, is calculated automatically.">
        {can && <button className="btn pri" onClick={save} disabled={busy || bad}>{busy ? "Saving…" : "Save changes"}</button>}
      </PageHead>
      <fieldset disabled={!can} style={{ border: 0, padding: 0, margin: 0 }}>
        <div className="grid g2 mb">
          <Card title="College (printed on every PDF)"><div className="fg">
            <label className="f full"><span className="t">College name</span><input value={cfg.college.name} onChange={(e) => setCol("name", e.target.value)} /></label>
            <label className="f full"><span className="t">Address</span><input value={cfg.college.addr} onChange={(e) => setCol("addr", e.target.value)} /></label>
            <label className="f"><span className="t">Academic year</span><input value={cfg.college.ay} placeholder="2025 – 2026 (Even)" onChange={(e) => setCol("ay", e.target.value)} /></label>
            <label className="f"><span className="t">w.e.f (effective from)</span><input value={cfg.college.wef} placeholder="22.06.2026 (V1)" onChange={(e) => setCol("wef", e.target.value)} /></label></div>
          </Card>
          <Card title="Working days">
            <div className="row wrap mb">{ALL_DAYS.map((d) => <label key={d} className="btn" style={cfg.days.includes(d) ? { background: "var(--pri)", color: "#fff", borderColor: "var(--pri)" } : {}}><input type="checkbox" hidden checked={cfg.days.includes(d)} onChange={(e) => set({ days: ALL_DAYS.filter((x) => (x === d ? e.target.checked : cfg.days.includes(x))) })} />{d}</label>)}</div>
            <p className="mut sm">Untick Saturday for a 5-day week, or tick Sunday if you need it.</p>
            <label className="f mt"><span className="t">Note printed under every timetable</span><input value={cfg.note} placeholder="Mentor Hour: 08.45 AM to 08.55 AM on all working days" onChange={(e) => set({ note: e.target.value })} /></label>
          </Card>
        </div>
        <Card title="Periods & hours"><div className="fg" style={{ gridTemplateColumns: "repeat(4,1fr)" }}>
          <label className="f"><span className="t">College starts at</span><input type="time" value={cfg.start} onChange={(e) => set({ start: e.target.value })} /></label>
          <label className="f"><span className="t">Periods per day</span><input type="number" min={1} max={12} value={cfg.n} onChange={(e) => set({ n: +e.target.value })} /></label>
          <label className="f"><span className="t">Default period (min)</span><input type="number" min={20} max={180} value={cfg.dur} onChange={(e) => set({ dur: +e.target.value })} /></label>
          <label className="f"><span className="t">College closes at</span>{cfg.autoEnd ? <div className="pill ok" style={{ padding: "9px 12px", display: "block" }}>{hhmm(lay.end)} (automatic)</div> : <input type="time" value={cfg.end} onChange={(e) => set({ end: e.target.value })} />}</label>
        </div>
          <label className="f"><span className="t">Different length per period (minutes, comma separated — optional)</span><input value={(cfg.durs ?? []).join(",")} placeholder="55,55,55,55,50,50,50" onChange={(e) => set({ durs: e.target.value.split(",").map((x) => +x.trim()).filter(Boolean) })} /></label>
          <label className="row sm mb"><input type="checkbox" checked={!cfg.autoEnd} onChange={(e) => set({ autoEnd: !e.target.checked })} />Set the closing time manually (otherwise it is calculated)</label>
          <label className="row sm"><input type="checkbox" checked={cfg.fill} onChange={(e) => set({ fill: e.target.checked })} />Fill every period — periods without a subject become a <b>Free Class</b></label>
        </Card>
        <Card title="Breaks" className="mt" right={<button className="btn sm" onClick={() => set({ breaks: [...cfg.breaks, { name: "New Break", after: Math.max(1, Math.min(cfg.n - 1, 2)), mins: 10 }] })}><Plus size={14} />Add break</button>}>
          <p className="mut sm mb">Say after which period a break comes and how long it lasts — its start and end times are worked out for you.</p>
          {cfg.breaks.map((b, i) => (
            <div className="row" key={i} style={{ alignItems: "flex-end", marginBottom: 6 }}>
              <label className="f" style={{ flex: 2, margin: 0 }}><span className="t">Name</span><input value={b.name} onChange={(e) => set({ breaks: cfg.breaks.map((x, j) => (j === i ? { ...x, name: e.target.value } : x)) })} /></label>
              <label className="f" style={{ flex: 1, margin: 0 }}><span className="t">Comes after period</span><input type="number" min={1} max={Math.max(1, cfg.n - 1)} value={b.after} onChange={(e) => set({ breaks: cfg.breaks.map((x, j) => (j === i ? { ...x, after: +e.target.value } : x)) })} /></label>
              <label className="f" style={{ flex: 1, margin: 0 }}><span className="t">Length (minutes)</span><input type="number" min={1} value={b.mins} onChange={(e) => set({ breaks: cfg.breaks.map((x, j) => (j === i ? { ...x, mins: +e.target.value } : x)) })} /></label>
              <button className="btn ico bad" onClick={() => set({ breaks: cfg.breaks.filter((_, j) => j !== i) })} aria-label="Remove break"><Trash2 size={15} /></button>
            </div>))}
          {!cfg.breaks.length && <p className="mut">No breaks — periods run back to back.</p>}
        </Card>
      </fieldset>
      <Card title="Daily schedule preview" className="mt">
        <div className="row" style={{ gap: 3, height: 46, marginBottom: 10 }}>{lay.items.map((x, i) => <div key={i} title={`${hhmm(x.s)}–${hhmm(x.e)}`} style={{ width: `${((x.e - x.s) / total) * 100}%`, height: "100%", borderRadius: 8, display: "grid", placeItems: "center", fontSize: 12, fontWeight: 700, background: x.kind === "b" ? "var(--warn-s)" : "var(--pri-s)", color: x.kind === "b" ? "var(--warn)" : "var(--pri)", overflow: "hidden" }}>{x.kind === "b" ? "☕" : `P${x.label}`}</div>)}</div>
        <div className="row wrap sm">{lay.items.map((x, i) => <Pill key={i} kind={x.kind === "b" ? "warn" : ""}>{x.kind === "b" ? x.label : `P${x.label}`} {to12(x.s)}–{to12(x.e)}</Pill>)}</div>
        {lay.warnings.map((w) => <div key={w} className="pill bad mt" style={{ display: "flex", whiteSpace: "normal" }}>{w}</div>)}
        {err && <div className="pill bad mt" style={{ display: "flex", whiteSpace: "normal" }} role="alert">{err}</div>}
        <p className="mut sm mt">Existing timetables keep the schedule they were generated with. Generate a new version to use the updated periods.</p>
      </Card>
    </>
  );
}
