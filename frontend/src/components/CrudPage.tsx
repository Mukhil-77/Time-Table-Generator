import { ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, Pencil, Plus, Search, Trash2 } from "lucide-react";
import { api } from "../api";
import { MasterCtx, toast, useAuth, useMaster } from "../store";
import type { Page } from "../types";
import { Card, Confirm, Empty, Modal, MultiPick, PageHead, Spinner } from "./ui";

export interface Opt { value: string | number; label: string }
export interface FieldDef {
  key: string; label: string; type?: "text" | "number" | "select" | "multi" | "check" | "date" | "textarea" | "password" | "email";
  options?: (m: MasterCtx) => Opt[]; groupOf?: (value: number, m: MasterCtx) => string; items?: (m: MasterCtx) => { value: number; label: string; group: string }[];
  required?: boolean; hint?: string; min?: number; max?: number; full?: boolean; placeholder?: string; blankOption?: string; nullable?: boolean;
}
export interface ColDef<T> { key: string; label: string; sort?: string; render?: (row: T, m: MasterCtx) => ReactNode; w?: number }
export interface FilterDef { key: string; label: string; options: (m: MasterCtx) => Opt[] }

interface Props<T extends { id: number }> {
  title: string; sub: string; path: string; noun: string; cols: ColDef<T>[]; fields?: FieldDef[]; filters?: FilterDef[]; defaults?: Record<string, any>;
  defaultSort?: string; search?: string; readOnly?: boolean; refreshMaster?: boolean; extra?: ReactNode; writeRoles?: string[]; bulk?: boolean; pageSize?: number;
}

export default function CrudPage<T extends { id: number }>(p: Props<T>) {
  const { user } = useAuth();
  const m = useMaster();
  const canWrite = !p.readOnly && !!user && (p.writeRoles ?? ["admin", "coordinator"]).includes(user.role);
  const [rows, setRows] = useState<T[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [sort, setSort] = useState(p.defaultSort ?? "id");
  const [order, setOrder] = useState<"asc" | "desc">("asc");
  const [page, setPage] = useState(1);
  const [size, setSize] = useState(p.pageSize ?? 15);
  const [flt, setFlt] = useState<Record<string, string>>({});
  const [sel, setSel] = useState<Set<number>>(new Set());
  const [edit, setEdit] = useState<{ row: T | null } | null>(null);
  const [del, setDel] = useState<number[] | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const r: Page<T> = await api.get(p.path, { q, sort, order, page, size, ...flt });
      setRows(r.items); setTotal(r.total);
    } catch (e: any) { setError(e.message); } finally { setLoading(false); }
  }, [p.path, q, sort, order, page, size, flt]);
  useEffect(() => { const t = setTimeout(load, q ? 250 : 0); return () => clearTimeout(t); }, [load, q]);
  useEffect(() => setSel(new Set()), [rows]);

  const after = async () => { if (p.refreshMaster !== false) await m.refresh().catch(() => {}); await load(); };
  const doDelete = async () => {
    if (!del) return;
    try {
      if (del.length === 1) { await api.del(`${p.path}/${del[0]}`); toast(`${p.noun} deleted`); }
      else { const r = await api.post(`${p.path}/bulk-delete`, { ids: del }); toast(`${r.deleted.length} deleted` + (r.failed.length ? `, ${r.failed.length} could not be deleted: ${r.failed[0].reason}` : ""), r.failed.length ? "err" : "ok"); }
      setDel(null); await after();
    } catch (e: any) { toast(e.message, "err"); setDel(null); }
  };
  const pages = Math.max(1, Math.ceil(total / size));
  const allOn = rows.length > 0 && rows.every((r) => sel.has(r.id));
  const sortBy = (k?: string) => { if (!k) return; if (sort === k) setOrder(order === "asc" ? "desc" : "asc"); else { setSort(k); setOrder("asc"); } setPage(1); };

  return (
    <>
      <PageHead title={p.title} sub={p.sub}>
        {canWrite && <button className="btn pri" onClick={() => setEdit({ row: null })}><Plus size={16} />Add {p.noun.toLowerCase()}</button>}
      </PageHead>
      {p.extra}
      <Card flush>
        <div className="row wrap" style={{ padding: 14 }}>
          <div style={{ position: "relative", width: 260 }}><Search size={15} style={{ position: "absolute", left: 11, top: 11, color: "var(--mut)" }} /><input style={{ paddingLeft: 32 }} placeholder={p.search ?? "Search…"} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} aria-label="Search" /></div>
          {p.filters?.map((f) => (
            <select key={f.key} style={{ width: "auto", minWidth: 140 }} value={flt[f.key] ?? ""} onChange={(e) => { setFlt({ ...flt, [f.key]: e.target.value }); setPage(1); }} aria-label={f.label}>
              <option value="">{f.label}: all</option>{f.options(m).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          ))}
          <span className="sp" />
          {canWrite && sel.size > 0 && <button className="btn bad" onClick={() => setDel([...sel])}><Trash2 size={15} />Delete {sel.size} selected</button>}
        </div>
        <div className="scroll">
          <table className="tbl">
            <thead><tr>
              {canWrite && p.bulk !== false && <th style={{ width: 36 }}><input type="checkbox" checked={allOn} onChange={(e) => setSel(e.target.checked ? new Set(rows.map((r) => r.id)) : new Set())} aria-label="Select all on this page" /></th>}
              {p.cols.map((c) => <th key={c.key} className={c.sort ? "s" : ""} style={c.w ? { width: c.w } : undefined} onClick={() => sortBy(c.sort)}>{c.label}{c.sort === sort && (order === "asc" ? <ArrowUp size={12} style={{ marginLeft: 4 }} /> : <ArrowDown size={12} style={{ marginLeft: 4 }} />)}</th>)}
              {canWrite && <th style={{ width: 90 }} />}
            </tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className={sel.has(r.id) ? "sel" : ""}>
                  {canWrite && p.bulk !== false && <td><input type="checkbox" checked={sel.has(r.id)} onChange={(e) => { const s = new Set(sel); e.target.checked ? s.add(r.id) : s.delete(r.id); setSel(s); }} aria-label="Select row" /></td>}
                  {p.cols.map((c) => <td key={c.key}>{c.render ? c.render(r, m) : String((r as any)[c.key] ?? "—")}</td>)}
                  {canWrite && <td><div className="row g8"><button className="btn ico sm" onClick={() => setEdit({ row: r })} aria-label="Edit"><Pencil size={14} /></button><button className="btn ico sm bad" onClick={() => setDel([r.id])} aria-label="Delete"><Trash2 size={14} /></button></div></td>}
                </tr>
              ))}
            </tbody>
          </table>
          {loading && <div className="empty"><Spinner /></div>}
          {!loading && error && <Empty title="Could not load" text={error} action={<button className="btn" onClick={load}>Retry</button>} />}
          {!loading && !error && rows.length === 0 && <Empty title={q || Object.values(flt).some(Boolean) ? "No matches" : `No ${p.noun.toLowerCase()} records yet`} text={q ? "Try a different search or clear the filters." : canWrite ? `Use “Add ${p.noun.toLowerCase()}” to create the first one, or run seed.bat for sample data.` : ""} />}
        </div>
        <div className="row" style={{ padding: 12, borderTop: "1px solid var(--line)" }}>
          <span className="mut sm">{total} {total === 1 ? "record" : "records"}</span><span className="sp" />
          <select style={{ width: "auto" }} value={size} onChange={(e) => { setSize(+e.target.value); setPage(1); }} aria-label="Rows per page">{[10, 15, 25, 50, 100].map((n) => <option key={n} value={n}>{n} / page</option>)}</select>
          <button className="btn ico sm" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous page"><ChevronLeft size={15} /></button>
          <span className="sm">Page {page} of {pages}</span>
          <button className="btn ico sm" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label="Next page"><ChevronRight size={15} /></button>
        </div>
      </Card>
      {edit && p.fields && <FormModal<T> {...p} fields={p.fields} row={edit.row} onClose={() => setEdit(null)} onSaved={async () => { setEdit(null); await after(); }} />}
      {del && <Confirm text={del.length === 1 ? `Delete this ${p.noun.toLowerCase()}? This cannot be undone.` : `Delete ${del.length} ${p.noun.toLowerCase()} records? This cannot be undone.`} onNo={() => setDel(null)} onYes={doDelete} />}
    </>
  );
}

function FormModal<T extends { id: number }>({ row, fields, path, noun, defaults, onClose, onSaved }: Props<T> & { fields: FieldDef[]; row: T | null; onClose(): void; onSaved(): void }) {
  const m = useMaster();
  const init = useMemo(() => { const o: Record<string, any> = { ...(defaults ?? {}) }; fields.forEach((f) => { if (row && f.type !== "password") o[f.key] = (row as any)[f.key]; else if (o[f.key] === undefined) o[f.key] = f.type === "multi" ? [] : f.type === "check" ? false : f.type === "number" ? "" : ""; }); return o; }, [row, fields, defaults]);
  const [v, setV] = useState<Record<string, any>>(init);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k: string, x: any) => setV((o) => ({ ...o, [k]: x }));
  const submit = async () => {
    setErr("");
    const body: Record<string, any> = {};
    for (const f of fields) {
      let x = v[f.key];
      if (f.type === "number") x = x === "" || x == null ? (f.required ? "" : null) : Number(x);
      if (f.type === "select" && typeof x === "string" && /^-?\d+$/.test(x) && f.options?.(m).some((o) => typeof o.value === "number")) x = Number(x);
      if ((f.type === "select") && (x === "" || x == null)) x = f.nullable ? null : f.required ? "" : x;
      if (f.required && (x === "" || x == null || (Array.isArray(x) && !x.length && f.type !== "multi"))) { setErr(`${f.label} is required`); return; }
      if (f.type === "password" && !x) continue;
      body[f.key] = x;
    }
    setBusy(true);
    try { row ? await api.patch(`${path}/${row.id}`, body) : await api.post(path, body); toast(`${noun} ${row ? "updated" : "created"}`); onSaved(); }
    catch (e: any) { setErr(e.message); setBusy(false); }
  };
  return (
    <Modal title={`${row ? "Edit" : "Add"} ${noun.toLowerCase()}`} onClose={onClose} wide={fields.some((f) => f.type === "multi")}
      footer={<><button className="btn" onClick={onClose}>Cancel</button><button className="btn pri" onClick={submit} disabled={busy}>{busy ? "Saving…" : "Save"}</button></>}>
      <form onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <div className="fg">
          {fields.map((f) => (
            <label className={`f ${f.full || f.type === "multi" || f.type === "textarea" ? "full" : ""}`} key={f.key}>
              <span className="t">{f.label}{f.required && " *"}</span>
              {f.type === "select" ? (
                <select value={v[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value)}>{(f.required && v[f.key] !== "" && v[f.key] != null) ? null : <option value="">{f.blankOption ?? "— choose —"}</option>}{f.options!(m).map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}</select>
              ) : f.type === "multi" ? (
                <MultiPick items={f.items!(m)} value={v[f.key] ?? []} onChange={(x) => set(f.key, x)} />
              ) : f.type === "check" ? (
                <input type="checkbox" checked={!!v[f.key]} onChange={(e) => set(f.key, e.target.checked)} />
              ) : f.type === "textarea" ? (
                <textarea rows={3} value={v[f.key] ?? ""} onChange={(e) => set(f.key, e.target.value)} />
              ) : (
                <input type={f.type ?? "text"} value={v[f.key] ?? ""} min={f.min} max={f.max} placeholder={f.placeholder ?? (row && f.type === "password" ? "Leave blank to keep the current password" : "")} autoComplete="off" onChange={(e) => set(f.key, e.target.value)} />
              )}
              {f.hint && <span className="hint mut">{f.hint}</span>}
            </label>
          ))}
        </div>
        {err && <div className="pill bad" style={{ marginTop: 6, whiteSpace: "normal" }} role="alert">{err}</div>}
        <button type="submit" hidden />
      </form>
    </Modal>
  );
}
