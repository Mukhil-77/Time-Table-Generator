import { ReactNode, useEffect, useRef } from "react";
import { Loader2, X } from "lucide-react";
import { useToasts } from "../store";

export const Spinner = () => <span className="spin" aria-label="Loading" />;
export const Empty = ({ title, text, action }: { title: string; text?: string; action?: ReactNode }) => (
  <div className="empty"><h3>{title}</h3>{text && <p>{text}</p>}{action && <div style={{ marginTop: 14 }}>{action}</div>}</div>
);
export const Pill = ({ kind = "", children }: { kind?: "ok" | "warn" | "bad" | "gray" | ""; children: ReactNode }) => <span className={`pill ${kind}`}>{children}</span>;
export const Card = ({ title, right, children, flush, className = "" }: { title?: ReactNode; right?: ReactNode; children: ReactNode; flush?: boolean; className?: string }) => (
  <div className={`card ${flush ? "flush" : ""} ${className}`}>
    {(title || right) && <div className="row" style={{ marginBottom: 12, padding: flush ? "14px 16px 0" : 0 }}><h2>{title}</h2><span className="sp" />{right}</div>}
    {children}
  </div>
);
export const PageHead = ({ title, sub, children }: { title: string; sub?: string; children?: ReactNode }) => (
  <div className="top"><div><h1>{title}</h1>{sub && <p className="sub">{sub}</p>}</div><span className="sp" /><div className="row wrap">{children}</div></div>
);

export function Modal({ title, onClose, children, wide, footer }: { title: string; onClose(): void; children: ReactNode; wide?: boolean; footer?: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  return (
    <div className="modal-bg" onMouseDown={(e) => e.target === e.currentTarget && onClose()} role="dialog" aria-modal="true" aria-label={title}>
      <div className={`modal ${wide ? "wide" : ""}`} ref={ref}>
        <div className="row"><h2>{title}</h2><span className="sp" /><button className="btn ico sm" onClick={onClose} aria-label="Close"><X size={16} /></button></div>
        <div style={{ marginTop: 12 }}>{children}</div>
        {footer && <div className="foot">{footer}</div>}
      </div>
    </div>
  );
}

export function Confirm({ text, onYes, onNo, busy, yes = "Delete" }: { text: ReactNode; onYes(): void; onNo(): void; busy?: boolean; yes?: string }) {
  return (
    <Modal title="Please confirm" onClose={onNo} footer={<><button className="btn" onClick={onNo}>Cancel</button><button className="btn pri" onClick={onYes} disabled={busy}>{busy && <Loader2 size={14} className="spin" />}{yes}</button></>}>
      <p>{text}</p>
    </Modal>
  );
}

export const Toasts = () => { const l = useToasts(); return <div className="toasts" aria-live="polite">{l.map((t) => <div key={t.id} className={`toast ${t.kind === "err" ? "err" : ""}`}>{t.text}</div>)}</div>; };

/** Multi-select with a global "Select all" and a tick per group (department): ticking a group ticks every item in it. */
export interface PickItem { value: number; label: string; group: string }
export function MultiPick({ items, value, onChange }: { items: PickItem[]; value: number[]; onChange(v: number[]): void }) {
  const groups = [...new Set(items.map((i) => i.group))];
  const set = new Set(value);
  const toggle = (ids: number[], on: boolean) => { const s = new Set(value); ids.forEach((i) => (on ? s.add(i) : s.delete(i))); onChange([...s]); };
  const tri = (ids: number[]) => { const n = ids.filter((i) => set.has(i)).length; return { all: n === ids.length && n > 0, some: n > 0 && n < ids.length }; };
  const Box = ({ ids, label, bold }: { ids: number[]; label: string; bold?: boolean }) => {
    const t = tri(ids);
    return <label className={bold ? "" : "lf"}><input type="checkbox" checked={t.all} ref={(el) => { if (el) el.indeterminate = t.some; }} onChange={(e) => toggle(ids, e.target.checked)} />{bold ? <b>{label}</b> : label}</label>;
  };
  if (!items.length) return <div className="pick mut">Nothing to pick yet.</div>;
  return (
    <div className="pick">
      <Box ids={items.map((i) => i.value)} label={`Select all (${items.length})`} bold />
      {groups.map((g) => { const its = items.filter((i) => i.group === g); return (
        <div className="grp" key={g}>
          <Box ids={its.map((i) => i.value)} label={`${g} (${its.length})`} bold />
          {its.map((i) => <label className="lf" key={i.value}><input type="checkbox" checked={set.has(i.value)} onChange={(e) => toggle([i.value], e.target.checked)} />{i.label}</label>)}
        </div>); })}
    </div>
  );
}

export function Donut({ parts, total, label }: { parts: { v: number; c: string }[]; total: number; label?: string }) {
  let acc = 0;
  const sum = parts.reduce((a, p) => a + p.v, 0) || 1;
  const stops = parts.map((p) => { const a = acc; acc += (p.v / sum) * 100; return `${p.c} ${a}% ${acc}%`; }).join(",");
  return <div className="donut" style={{ background: `conic-gradient(${stops || "var(--line) 0 100%"})` }}><div><b style={{ fontSize: 20 }}>{total}</b><span className="mut sm">{label}</span></div></div>;
}

export const Bar = ({ pct, color }: { pct: number; color?: string }) => <div className="bar"><i style={{ width: `${Math.min(100, pct)}%`, background: color }} /></div>;
