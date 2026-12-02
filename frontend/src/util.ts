import type { ClassGroup, Config, Dept, Item } from "./types";

export const ROMAN: Record<number, string> = { 1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI" };
export const ALL_DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
export const DAY_FULL: Record<string, string> = { Mon: "Monday", Tue: "Tuesday", Wed: "Wednesday", Thu: "Thursday", Fri: "Friday", Sat: "Saturday", Sun: "Sunday" };
export const FREE = "FREE";

export const classLabel = (c: ClassGroup, deps: Dept[]) => `${deps.find((d) => d.id === c.dept_id)?.code ?? "?"} ${ROMAN[c.year] ?? c.year}${c.section ? "-" + c.section : ""}`;
export const mins = (t: string) => { const [h, m] = t.split(":").map(Number); return h * 60 + m; };
export const hhmm = (x: number) => `${String(Math.floor(x / 60)).padStart(2, "0")}:${String(x % 60).padStart(2, "0")}`;
export const to12 = (x: number) => { const h = Math.floor(x / 60), m = x % 60; return `${((h + 11) % 12) + 1}:${String(m).padStart(2, "0")}`; };

/** Periods and automatically placed breaks - identical rules to the server (a break comes after period N and lasts X minutes). */
export function layout(cfg: Pick<Config, "start" | "dur" | "durs" | "n" | "breaks" | "autoEnd" | "end">): { items: Item[]; warnings: string[]; end: number } {
  const items: Item[] = [], warnings: string[] = [];
  let t = mins(cfg.start);
  cfg.breaks.forEach((b) => {
    if (!(b.after >= 1 && b.after < cfg.n)) warnings.push(`${b.name}: must come after a period between 1 and ${cfg.n - 1}`);
    if (!(b.mins > 0)) warnings.push(`${b.name}: length must be above 0 minutes`);
  });
  for (let p = 0; p < cfg.n; p++) {
    const d = cfg.durs?.[p] || cfg.dur;
    items.push({ period: p, kind: "p", label: `${p + 1}`, s: t, e: t + d });
    t += d;
    cfg.breaks.filter((b) => b.after === p + 1 && p + 1 < cfg.n && b.mins > 0).forEach((b) => { items.push({ period: -1, kind: "b", label: b.name, s: t, e: t + b.mins }); t += b.mins; });
  }
  if (!cfg.autoEnd && cfg.end && t > mins(cfg.end)) warnings.push(`Day ends at ${hhmm(t)}, after closing time ${cfg.end}`);
  return { items, warnings, end: t };
}

/** Stable pastel colour per subject (like the coloured cards in the reference timetable). */
const PALETTE = [["#e8f1ff", "#2563eb"], ["#e6f7ee", "#16a34a"], ["#fff1e0", "#ea580c"], ["#fdecec", "#dc2626"], ["#f1eaff", "#7c3aed"], ["#e0f7f6", "#0d9488"], ["#fff8db", "#b7791f"], ["#ffe8f3", "#db2777"]];
export const colorOf = (id: string | number) => PALETTE[Math.abs([...String(id)].reduce((a, c) => a * 31 + c.charCodeAt(0), 7)) % PALETTE.length];

export const today = () => new Date().toISOString().slice(0, 10);
export const fmtDate = (s: string) => new Date(s).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
export const fmtTime = (s: string) => new Date(s).toLocaleString(undefined, { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
