import { useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Download } from "lucide-react";
import { api } from "../api";
import { toast, useMaster } from "../store";
import type { Page, TTMeta } from "../types";
import { Bar, Card, Empty, PageHead, Pill, Spinner } from "../components/ui";

function useTimetables() {
  const [list, setList] = useState<TTMeta[]>([]);
  const [tid, setTid] = useState<number | "">("");
  useEffect(() => { api.get("/schedule/timetables", { size: 100 }).then((r: Page<TTMeta>) => { setList(r.items); const p = r.items.find((t) => t.status === "published") ?? r.items[0]; if (p) setTid(p.id); }).catch(() => {}); }, []);
  return { list, tid, setTid };
}
const TTSelect = ({ list, tid, setTid }: ReturnType<typeof useTimetables>) => (
  <select style={{ width: "auto", minWidth: 240 }} value={tid} onChange={(e) => setTid(+e.target.value)} aria-label="Timetable version">{list.map((t) => <option key={t.id} value={t.id}>{t.name} — {t.status}</option>)}</select>
);

export function Workload() {
  const m = useMaster();
  const T = useTimetables();
  const [tab, setTab] = useState<"faculty" | "rooms">("faculty");
  const [rows, setRows] = useState<any[] | null>(null);
  const [sort, setSort] = useState<{ k: string; d: 1 | -1 }>({ k: "periods", d: -1 });
  useEffect(() => { if (T.tid === "") return; setRows(null); api.get(tab === "faculty" ? "/report/workload" : "/report/rooms", { tid: T.tid }).then((r) => setRows(r.items)); }, [T.tid, tab]);
  const sorted = useMemo(() => (rows ?? []).slice().sort((a, b) => (typeof a[sort.k] === "number" ? a[sort.k] - b[sort.k] : String(a[sort.k] ?? "").localeCompare(String(b[sort.k] ?? ""))) * sort.d), [rows, sort]);
  const H = ({ k, children }: { k: string; children: string }) => <th className="s" onClick={() => setSort({ k, d: sort.k === k ? (-sort.d as 1 | -1) : 1 })}>{children}{sort.k === k && (sort.d === 1 ? <ArrowUp size={12} /> : <ArrowDown size={12} />)}</th>;
  return (
    <>
      <PageHead title="Workload" sub="Faculty teaching load and room utilisation for a timetable version"><TTSelect {...T} /></PageHead>
      <div className="tabs mb"><button className={tab === "faculty" ? "on" : ""} onClick={() => setTab("faculty")}>Faculty</button><button className={tab === "rooms" ? "on" : ""} onClick={() => setTab("rooms")}>Rooms</button></div>
      <Card flush>
        {T.tid === "" ? <Empty title="No timetable yet" text="Generate a timetable first." /> : !rows ? <div className="empty"><Spinner /></div> : tab === "faculty" ? (
          <table className="tbl"><thead><tr><H k="name">Faculty</H><H k="abbr">ID</H><H k="periods">Periods / week</H><th style={{ width: 220 }}>Load</th><H k="free_slots">Free slots</H><H k="busiest_day">Busiest day</H></tr></thead>
            <tbody>{sorted.map((r) => <tr key={r.id}><td><b>{r.name}</b></td><td><Pill kind="gray">{r.abbr}</Pill></td><td>{r.periods} / {r.max_week}</td><td><Bar pct={(100 * r.periods) / r.max_week} color={r.periods > r.max_week * 0.85 ? "var(--bad)" : undefined} /></td><td>{r.free_slots}</td><td>{r.busiest_day ? `${r.busiest_day} (${r.busiest_count})` : "—"}</td></tr>)}</tbody></table>
        ) : (
          <table className="tbl"><thead><tr><H k="name">Room</H><H k="type">Type</H><H k="used">Periods used</H><th style={{ width: 240 }}>Utilisation</th><H k="pct">%</H></tr></thead>
            <tbody>{sorted.map((r) => <tr key={r.id}><td><b>{r.name}</b></td><td><Pill kind={r.type === "lab" ? "warn" : ""}>{r.type}</Pill></td><td>{r.used} / {r.capacity}</td><td><Bar pct={r.pct} /></td><td>{r.pct}%</td></tr>)}</tbody></table>
        )}
      </Card>
      <span hidden>{m.data.rooms.length}</span>
    </>
  );
}

export default function Reports() {
  const m = useMaster();
  const T = useTimetables();
  const [cls, setCls] = useState("");
  const [fac, setFac] = useState("");
  const [busy, setBusy] = useState("");
  const dl = async (fmt: "pdf" | "xlsx", kind: "class" | "faculty", ids = "") => {
    setBusy(`${fmt}${kind}${ids}`);
    try { await api.download(`/report/export/${fmt}`, { tid: T.tid, kind, ids }, `timetable-${kind}.${fmt}`); toast("Download started"); } catch (e: any) { toast(e.message, "err"); } finally { setBusy(""); }
  };
  const Btn = ({ fmt, kind, ids, label }: { fmt: "pdf" | "xlsx"; kind: "class" | "faculty"; ids?: string; label: string }) => <button className="btn" disabled={!!busy || T.tid === ""} onClick={() => dl(fmt, kind, ids)}><Download size={15} />{busy === `${fmt}${kind}${ids ?? ""}` ? "Preparing…" : label}</button>;
  return (
    <>
      <PageHead title="Reports & Exports" sub="Print-ready PDFs in the college format, and Excel workbooks"><TTSelect {...T} /></PageHead>
      <div className="grid g3">
        <Card title="Class timetables"><p className="mut sm mb">One page per class: details table, timing grid with breaks, merged labs and the course table.</p>
          <div className="row wrap mb"><Btn fmt="pdf" kind="class" label="PDF · all classes" /><Btn fmt="xlsx" kind="class" label="Excel · all classes" /></div>
          <div className="row"><select value={cls} onChange={(e) => setCls(e.target.value)} aria-label="Class"><option value="">Choose a class…</option>{m.data.classes.map((c) => <option key={c.id} value={c.id}>{m.cls(c.id)}</option>)}</select><Btn fmt="pdf" kind="class" ids={cls} label="PDF" /></div>
        </Card>
        <Card title="Faculty timetables"><p className="mut sm mb">Each faculty member's week across all classes.</p>
          <div className="row wrap mb"><Btn fmt="pdf" kind="faculty" label="PDF · all faculty" /><Btn fmt="xlsx" kind="faculty" label="Excel · all faculty" /></div>
          <div className="row"><select value={fac} onChange={(e) => setFac(e.target.value)} aria-label="Faculty"><option value="">Choose faculty…</option>{m.data.faculty.map((f) => <option key={f.id} value={f.id}>{f.name} ({f.abbr})</option>)}</select><Btn fmt="pdf" kind="faculty" ids={fac} label="PDF" /></div>
        </Card>
        <Card title="Timetable versions"><div style={{ maxHeight: 190, overflow: "auto" }}>{T.list.map((t) => <div key={t.id} className="row sm" style={{ padding: "7px 0", borderBottom: "1px solid var(--line)" }}><b>{t.name}</b><span className="sp" /><Pill kind={t.status === "published" ? "ok" : "warn"}>{t.status}</Pill></div>)}{!T.list.length && <p className="mut">No versions yet.</p>}</div></Card>
      </div>
    </>
  );
}
