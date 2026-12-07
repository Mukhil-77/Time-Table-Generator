export interface User { tenant_id: number; tenant_name: string; id: number; name: string; email: string; role: "admin" | "coordinator" | "faculty"; dept_id: number | null; faculty_id: number | null; active: boolean }
export interface Dept { id: number; code: string; name: string; head: string | null }
export interface Room { id: number; name: string; type: "classroom" | "lab" | "hall"; capacity: number; building: string }
export interface ClassGroup { id: number; dept_id: number; year: number; section: string; strength: number; room_id: number | null; hall: string; mentor: string; semester_text: string }
export interface Subject { id: number; code: string; name: string; dept_id: number; year: number; type: "T" | "L"; category: string; hours: number; credits: number; joint: boolean; faculty_ids: number[] }
export interface Faculty { id: number; abbr: string; name: string; dept_id: number | null; email: string; max_day: number; max_week: number; active: boolean }
export interface Snapshot { departments: Dept[]; rooms: Room[]; classes: ClassGroup[]; subjects: Subject[]; faculty: Faculty[] }
export interface Brk { name: string; after: number; mins: number }
export interface Config { start: string; dur: number; durs: number[]; n: number; days: string[]; fill: boolean; autoEnd: boolean; end: string; note: string; breaks: Brk[]; college: { name: string; addr: string; ay: string; wef: string } }
export interface Cell { s: string; f: string[]; r: number | null }
export type Grid = (Cell | null)[][]; // [day][period]
export interface TTMeta { id: number; name: string; academic_year: string; term: string; status: "draft" | "published"; rev: number; created_by: string; created_at: string; updated_at: string; stats: any }
export interface TTDetail extends TTMeta { config: Config; tt: Record<string, Grid>; issues: string[]; bad: string[] }
export interface Page<T> { items: T[]; total: number; page: number; size: number }
export interface Item { period: number; kind: "p" | "b"; label: string; s: number; e: number }
