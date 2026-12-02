import type { ClassGroup, Dept, Faculty, Room, Subject } from "../types";
import CrudPage, { Opt } from "../components/CrudPage";
import { Pill } from "../components/ui";
import { ROMAN, fmtDate, fmtTime } from "../util";

const deptOpts = (m: any): Opt[] => m.data.departments.map((d: Dept) => ({ value: d.id, label: `${d.name} (${d.code})` }));
const yearOpts: Opt[] = [1, 2, 3, 4, 5, 6].map((y) => ({ value: y, label: `Year ${ROMAN[y]}` }));
const facOpts = (m: any): Opt[] => m.data.faculty.map((f: Faculty) => ({ value: f.id, label: `${f.name} (${f.abbr})` }));

export const Departments = () => (
  <CrudPage<Dept> title="Departments" sub="Create and manage the departments of your college" path="/academic/departments" noun="Department" defaultSort="code" search="Search code, name, head…"
    cols={[{ key: "code", label: "Code", sort: "code", render: (r) => <Pill>{r.code}</Pill> }, { key: "name", label: "Name", sort: "name", render: (r) => <b>{r.name}</b> }, { key: "head", label: "Head of department", sort: "head" },
      { key: "n", label: "Classes · Subjects · Faculty", render: (r, m) => `${m.data.classes.filter((c) => c.dept_id === r.id).length} · ${m.data.subjects.filter((c) => c.dept_id === r.id).length} · ${m.data.faculty.filter((c) => c.dept_id === r.id).length}` }]}
    fields={[{ key: "code", label: "Code", required: true, hint: "Short unique code, e.g. CSE" }, { key: "name", label: "Full name", required: true }, { key: "head", label: "Head of department", full: true }]} />
);

export const Classes = () => (
  <CrudPage<ClassGroup> title="Classes" sub="Classes and sections. Each class receives every subject of its department and year." path="/academic/classes" noun="Class" defaultSort="year" search="Search section, mentor, hall…"
    filters={[{ key: "dept_id", label: "Department", options: deptOpts }, { key: "year", label: "Year", options: () => yearOpts }]}
    cols={[{ key: "label", label: "Class", render: (r, m) => <b>{m.cls(r.id)}</b> }, { key: "dept", label: "Department", render: (r, m) => m.deptName(r.dept_id) }, { key: "year", label: "Year", sort: "year", render: (r) => ROMAN[r.year] },
      { key: "strength", label: "Students", sort: "strength" }, { key: "room", label: "Home room", render: (r, m) => m.room(r.room_id) }, { key: "mentor", label: "Chief mentor", sort: "mentor" }]}
    defaults={{ year: 1, strength: 60 }}
    fields={[{ key: "dept_id", label: "Department", type: "select", options: deptOpts, required: true }, { key: "year", label: "Year", type: "select", options: () => yearOpts, required: true },
      { key: "section", label: "Section", hint: "A, B, C … or leave blank when the year has one class" }, { key: "strength", label: "Number of students", type: "number", min: 0 },
      { key: "room_id", label: "Home classroom", type: "select", nullable: true, blankOption: "— none —", options: (m) => m.data.rooms.filter((r) => r.type !== "lab").map((r) => ({ value: r.id, label: `${r.name} (${r.capacity})` })) },
      { key: "hall", label: "Lecturer hall (printed on PDF)" }, { key: "mentor", label: "Chief mentor", full: true }, { key: "semester_text", label: "Year / Semester text", placeholder: "IV / S7 (Even)", full: true }]} />
);

export const Subjects = () => (
  <CrudPage<Subject> title="Subjects" sub="Courses with weekly periods, type and eligible faculty" path="/academic/subjects" noun="Subject" defaultSort="code" search="Search code or title…" pageSize={25}
    filters={[{ key: "dept_id", label: "Department", options: deptOpts }, { key: "year", label: "Year", options: () => yearOpts }, { key: "type", label: "Type", options: () => [{ value: "T", label: "Theory" }, { value: "L", label: "Lab" }] }]}
    cols={[{ key: "code", label: "Code", sort: "code", render: (r) => <Pill kind="gray">{r.code}</Pill> }, { key: "name", label: "Course title", sort: "name", render: (r) => <b>{r.name}</b> }, { key: "dept", label: "Dept · Year", render: (r, m) => `${m.dept(r.dept_id)} · ${ROMAN[r.year]}` },
      { key: "type", label: "Type", sort: "type", render: (r) => <Pill kind={r.type === "L" ? "warn" : ""}>{r.category || r.type}</Pill> }, { key: "hours", label: "Hrs/wk", sort: "hours" }, { key: "credits", label: "Credits", sort: "credits" },
      { key: "f", label: "Taught by", render: (r, m) => <>{r.faculty_ids.map((i) => <Pill key={i} kind="gray">{m.faculty(i)?.abbr ?? "?"}</Pill>)}{r.joint && <Pill kind="ok">joint</Pill>}</> }]}
    defaults={{ type: "T", category: "T", hours: 3, credits: 3, year: 1, faculty_ids: [] }}
    fields={[{ key: "name", label: "Course title", required: true }, { key: "code", label: "Code", required: true }, { key: "dept_id", label: "Department", type: "select", options: deptOpts, required: true }, { key: "year", label: "Year", type: "select", options: () => yearOpts, required: true },
      { key: "type", label: "Scheduling type", type: "select", required: true, options: () => [{ value: "T", label: "Theory (one period at a time)" }, { value: "L", label: "Lab (two consecutive periods)" }] }, { key: "category", label: "Type label on PDF", hint: "T, PEC, EEC, L …" },
      { key: "hours", label: "Periods per week", type: "number", min: 1, max: 12, required: true, hint: "Labs need an even number" }, { key: "credits", label: "Credits", type: "number", min: 0 },
      { key: "joint", label: "Joint teaching (all ticked faculty teach together)", type: "check", full: true },
      { key: "faculty_ids", label: "Eligible faculty", type: "multi", items: (m) => m.data.faculty.map((f) => ({ value: f.id, label: `${f.name} (${f.abbr})`, group: m.deptName(f.dept_id) })) }]} />
);

export const FacultyPage = () => (
  <CrudPage<Faculty> title="Faculty" sub="Faculty members, workload limits and availability" path="/academic/faculty" noun="Faculty" defaultSort="name" search="Search name, ID, e-mail…" pageSize={25}
    filters={[{ key: "dept_id", label: "Department", options: deptOpts }, { key: "active", label: "Status", options: () => [{ value: "true", label: "Active" }, { value: "false", label: "Inactive" }] }]}
    cols={[{ key: "name", label: "Name", sort: "name", render: (r) => <b>{r.name}</b> }, { key: "abbr", label: "ID", sort: "abbr", render: (r) => <Pill kind="gray">{r.abbr}</Pill> }, { key: "dept", label: "Department", render: (r, m) => m.dept(r.dept_id) },
      { key: "s", label: "Subjects they can teach", render: (r, m) => { const s = m.data.subjects.filter((x) => x.faculty_ids.includes(r.id)); return <>{s.slice(0, 3).map((x) => <Pill key={x.id}>{x.code}</Pill>)}{s.length > 3 && <Pill kind="gray">+{s.length - 3}</Pill>}{!s.length && <span className="mut">none</span>}</>; } },
      { key: "max_week", label: "Limits (day / week)", sort: "max_week", render: (r) => `${r.max_day} / ${r.max_week}` }, { key: "active", label: "Status", sort: "active", render: (r) => <Pill kind={r.active ? "ok" : "gray"}>{r.active ? "Active" : "Inactive"}</Pill> }]}
    defaults={{ max_day: 5, max_week: 20, active: true }}
    fields={[{ key: "name", label: "Full name", required: true }, { key: "abbr", label: "Abbreviation / employee ID", required: true, hint: "Unique, e.g. JT" }, { key: "dept_id", label: "Department", type: "select", options: deptOpts, nullable: true, blankOption: "— none —" }, { key: "email", label: "E-mail", type: "email" },
      { key: "max_day", label: "Max periods per day", type: "number", min: 1, max: 12 }, { key: "max_week", label: "Max periods per week", type: "number", min: 1, max: 60 }, { key: "active", label: "Active", type: "check" }]} />
);

export const Rooms = () => (
  <CrudPage<Room> title="Rooms" sub="Classrooms, laboratories and halls used when allocating rooms" path="/academic/rooms" noun="Room" defaultSort="name" search="Search room or building…"
    filters={[{ key: "type", label: "Type", options: () => [{ value: "classroom", label: "Classroom" }, { value: "lab", label: "Lab" }, { value: "hall", label: "Hall" }] }]}
    cols={[{ key: "name", label: "Room", sort: "name", render: (r) => <b>{r.name}</b> }, { key: "type", label: "Type", sort: "type", render: (r) => <Pill kind={r.type === "lab" ? "warn" : r.type === "hall" ? "ok" : ""}>{r.type}</Pill> }, { key: "capacity", label: "Capacity", sort: "capacity" }, { key: "building", label: "Building", sort: "building" }]}
    defaults={{ type: "classroom", capacity: 60 }}
    fields={[{ key: "name", label: "Room name", required: true }, { key: "type", label: "Type", type: "select", required: true, options: () => [{ value: "classroom", label: "Classroom" }, { value: "lab", label: "Laboratory" }, { value: "hall", label: "Hall" }] }, { key: "capacity", label: "Capacity", type: "number", min: 1, required: true }, { key: "building", label: "Building / block" }]} />
);

interface Sub { id: number; date: string; class_id: number; period: number; subject_id: number | null; original_faculty_id: number; substitute_faculty_id: number; reason: string; status: string }
export const Substitutions = () => (
  <CrudPage<Sub> title="Substitutions" sub="Cover for absent faculty. The substitute must be free in the published timetable." path="/schedule/substitutions" noun="Substitution" defaultSort="date" refreshMaster={false} search="Search reason or date…"
    filters={[{ key: "status", label: "Status", options: () => ["pending", "approved", "rejected", "completed"].map((s) => ({ value: s, label: s })) }]}
    cols={[{ key: "date", label: "Date", sort: "date", render: (r) => fmtDate(r.date) }, { key: "class", label: "Class", render: (r, m) => m.cls(r.class_id) }, { key: "period", label: "Period", sort: "period", render: (r) => `P${r.period}` },
      { key: "o", label: "Absent", render: (r, m) => m.faculty(r.original_faculty_id)?.name ?? "?" }, { key: "s", label: "Substitute", render: (r, m) => <b>{m.faculty(r.substitute_faculty_id)?.name ?? "?"}</b> },
      { key: "status", label: "Status", sort: "status", render: (r) => <Pill kind={r.status === "approved" || r.status === "completed" ? "ok" : r.status === "rejected" ? "bad" : "warn"}>{r.status}</Pill> }, { key: "reason", label: "Reason" }]}
    defaults={{ status: "pending", period: 1 }}
    fields={[{ key: "date", label: "Date", type: "date", required: true }, { key: "period", label: "Period (1, 2, 3 …)", type: "number", min: 1, max: 12, required: true },
      { key: "class_id", label: "Class", type: "select", required: true, options: (m) => m.data.classes.map((c) => ({ value: c.id, label: m.cls(c.id) })) },
      { key: "subject_id", label: "Subject (optional)", type: "select", nullable: true, blankOption: "— any —", options: (m) => m.data.subjects.map((s) => ({ value: s.id, label: `${s.code} · ${s.name}` })) },
      { key: "original_faculty_id", label: "Absent faculty", type: "select", required: true, options: facOpts }, { key: "substitute_faculty_id", label: "Substitute faculty", type: "select", required: true, options: facOpts },
      { key: "status", label: "Status", type: "select", required: true, options: () => ["pending", "approved", "rejected", "completed"].map((s) => ({ value: s, label: s })) }, { key: "reason", label: "Reason", type: "textarea" }]} />
);

interface U { id: number; name: string; email: string; role: string; dept_id: number | null; faculty_id: number | null; active: boolean }
export const UsersPage = () => (
  <CrudPage<U> title="Users" sub="Accounts and roles: administrator, department coordinator, faculty" path="/auth/users" noun="User" defaultSort="name" refreshMaster={false} writeRoles={["admin"]} search="Search name or e-mail…"
    filters={[{ key: "role", label: "Role", options: () => ["admin", "coordinator", "faculty"].map((r) => ({ value: r, label: r })) }]}
    cols={[{ key: "name", label: "Name", sort: "name", render: (r) => <b>{r.name}</b> }, { key: "email", label: "E-mail", sort: "email" }, { key: "role", label: "Role", sort: "role", render: (r) => <Pill kind={r.role === "admin" ? "bad" : r.role === "coordinator" ? "warn" : ""}>{r.role}</Pill> },
      { key: "f", label: "Linked faculty", render: (r, m) => (r.faculty_id ? m.faculty(r.faculty_id)?.name ?? "?" : "—") }, { key: "active", label: "Status", render: (r) => <Pill kind={r.active ? "ok" : "gray"}>{r.active ? "Active" : "Disabled"}</Pill> }]}
    defaults={{ role: "faculty", active: true }}
    fields={[{ key: "name", label: "Full name", required: true }, { key: "email", label: "E-mail", type: "email", required: true }, { key: "role", label: "Role", type: "select", required: true, options: () => ["admin", "coordinator", "faculty"].map((r) => ({ value: r, label: r })) },
      { key: "faculty_id", label: "Linked faculty member", type: "select", nullable: true, blankOption: "— none —", options: facOpts, hint: "Lets a faculty user see their own timetable" }, { key: "dept_id", label: "Department", type: "select", nullable: true, blankOption: "— none —", options: deptOpts },
      { key: "active", label: "Account active", type: "check" }, { key: "password", label: "Password", type: "password", hint: "At least 8 characters" }]} />
);

interface Au { id: number; ts: string; user_name: string; service: string; action: string; entity: string; entity_id: string | null; detail: string }
export const AuditLog = () => (
  <CrudPage<Au> title="Audit Log" sub="Every create, update, delete, publish and generate action, with who did it" path="/auth/audit" noun="Event" readOnly refreshMaster={false} bulk={false} pageSize={25} search="Search user, entity, detail…"
    filters={[{ key: "service", label: "Service", options: () => ["academic", "schedule", "auth"].map((s) => ({ value: s, label: s })) }, { key: "action", label: "Action", options: () => ["create", "update", "delete", "generate", "publish", "unpublish", "edit", "move"].map((s) => ({ value: s, label: s })) }]}
    cols={[{ key: "ts", label: "When", render: (r) => fmtTime(r.ts) }, { key: "user", label: "User", render: (r) => <b>{r.user_name}</b> }, { key: "service", label: "Service", render: (r) => <Pill kind="gray">{r.service}</Pill> },
      { key: "action", label: "Action", render: (r) => <Pill kind={r.action === "delete" ? "bad" : r.action === "create" || r.action === "generate" ? "ok" : ""}>{r.action}</Pill> }, { key: "entity", label: "Entity" }, { key: "detail", label: "Detail" }]} />
);
