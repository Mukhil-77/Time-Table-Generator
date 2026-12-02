"""Timetable engine: CP-SAT model, schedule layout, diagnosis and validation.

Shapes shared with the UI:
  cfg      = {start, dur, durs?:[min per period], n, days?:["Mon",..], fill?:bool, autoEnd?:bool, end?, note?,
              breaks:[{name, after:<period number>, mins}]}   (legacy breaks with explicit s/e times still work)
  secs     = [{id, dept, year, sec?, label?}]           (a class / section)
  subjects = [{c, n, t:'T'|'L', w, f:[faculty ids], dept?, year?, joint?}]
             a subject applies to sections with the same dept + year; joint=True -> all listed faculty co-teach
  timetable= {section id: [day][period] -> None | {s: subject code, f: [faculty ids]}}
"""
from collections import defaultdict

from ortools.sat.python import cp_model
from tt_common.layout import DAY_NAMES, DAYS, FREE, applies, closing, days_of, gap_after, hhmm, layout, mins  # noqa: F401





class Infeasible(Exception):
    def __init__(self, reasons):
        self.reasons = reasons if isinstance(reasons, list) else [reasons]
        super().__init__("; ".join(self.reasons))














def is_joint(sb):
    return bool(sb.get("joint")) and len(sb["f"]) > 1


def _label(sec):
    return sec.get("label") or sec["id"]


def diagnose(cfg, secs, subjects, faculty_ids, max_day, max_week, limits=None):
    n, gp = cfg["n"], gap_after(layout(cfg)[0])
    nd = len(days_of(cfg))
    why, slots, cap = [], nd * cfg["n"], min(max_week, max_day * nd)
    used = [sb for sb in subjects if any(applies(sb, s) for s in secs)]
    for sb in used:
        if not sb["f"]:
            why.append(f"{sb['c']} has no eligible faculty")
        for f in sb["f"]:
            if f not in faculty_ids:
                why.append(f"{sb['c']} references unknown faculty '{f}'")
        if sb["t"] == "L" and sb["w"] % 2:
            why.append(f"{sb['c']} is a lab, so weekly periods must be even (got {sb['w']})")
    for sec in secs:
        need = sum(sb["w"] for sb in subjects if applies(sb, sec))
        if need > slots:
            why.append(f"{_label(sec)} needs {need} periods/week but only {slots} teaching slots exist")
    if any(sb["t"] == "L" for sb in used) and not any(p + 1 < n and not gp.get(p) for p in range(n)):
        why.append("Labs need two consecutive periods, but breaks separate every pair of periods")
    for f in faculty_ids:
        ld_, lw_ = (limits or {}).get(f, (max_day, max_week))
        cap = min(lw_, ld_ * nd)
        forced = 0
        for sb in used:
            if sb["f"] == [f] or (is_joint(sb) and f in sb["f"]):
                forced += sb["w"] * sum(1 for s in secs if applies(sb, s))
        if forced > cap:
            why.append(f"{f} is the sole/joint teacher for {forced} periods/week, above the limit of {cap}")
    return why


def _components(secs, subjects):
    """Sections that share no faculty are independent, so they are solved separately (much faster)."""
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for s in secs:
        key = ("s", s["id"])
        find(key)
        for sb in subjects:
            if applies(sb, s):
                for f in sb["f"]:
                    parent[find(key)] = find(("f", f))
    groups = defaultdict(list)
    for s in secs:
        groups[find(("s", s["id"]))].append(s)
    return list(groups.values())


def _solve(cfg, secs, subjects, max_day, max_week, time_limit, limits=None):
    n, gp, DAYS = cfg["n"], gap_after(layout(cfg)[0]), len(days_of(cfg))
    m = cp_model.CpModel()
    X, cov_s, cov_f, per_day, obj = {}, defaultdict(list), defaultdict(list), defaultdict(list), []
    fids = set()
    for sec in secs:
        s = sec["id"]
        for sb in subjects:
            if not applies(sb, sec):
                continue
            ln = 2 if sb["t"] == "L" else 1
            opts = [tuple(sb["f"])] if is_joint(sb) else [(f,) for f in sb["f"]]
            z = {o: m.new_bool_var(f"z_{s}_{sb['c']}_{'_'.join(o)}") for o in opts}
            m.add(sum(z.values()) == 1)  # one teacher (or one joint team) per subject per section
            starts = []
            for o in opts:
                fids.update(o)
                for d in range(DAYS):
                    for p in range(n - ln + 1):
                        if ln == 2 and gp.get(p):
                            continue
                        v = m.new_bool_var(f"x_{s}_{sb['c']}_{'_'.join(o)}_{d}_{p}")
                        X[(s, sb["c"], o, d, p, ln)] = v
                        m.add_implication(v, z[o])
                        starts.append(v)
                        per_day[(s, sb["c"], d)].append(v)
                        obj.append(p * v)  # prefer early periods -> fewer free gaps
                        for k in range(ln):
                            cov_s[(s, d, p + k)].append(v)
                            for f in o:
                                cov_f[(f, d, p + k)].append(v)
            m.add(sum(starts) == sb["w"] // ln)
    for vs in cov_s.values():
        m.add_at_most_one(vs)  # a section never has two sessions at once
    for vs in cov_f.values():
        m.add_at_most_one(vs)  # a faculty member never teaches two sections at once
    loads = []
    for f in sorted(fids):
        ld_, lw_ = (limits or {}).get(f, (max_day, max_week))
        week = []
        for d in range(DAYS):
            day = [v for p in range(n) for v in cov_f.get((f, d, p), [])]
            if day:
                m.add(sum(day) <= ld_)
            week += day
        if week:
            m.add(sum(week) <= lw_)
            ld = m.new_int_var(0, DAYS * n, f"load_{f}")
            m.add(ld == sum(week))
            loads.append(ld)
    for vs in per_day.values():  # spread each subject over the week
        extra = m.new_int_var(0, n, "extra")
        m.add(extra >= sum(vs) - 1)
        obj.append(10 * extra)
    if loads:  # fair workload
        top = m.new_int_var(0, DAYS * n, "top")
        m.add_max_equality(top, loads)
        obj.append(3 * top)
    m.minimize(sum(obj))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit
    solver.parameters.num_workers = 8
    solver.parameters.random_seed = 7
    st = solver.solve(m)
    if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        names = ", ".join(_label(s) for s in secs[:4])
        if st == cp_model.INFEASIBLE:
            raise Infeasible([f"The constraints contradict each other for {names}: try fewer weekly periods, "
                              "more eligible faculty, higher workload limits or fewer breaks"])
        raise Infeasible([f"No solution found within {time_limit:.0f}s for {names} - simplify the inputs or raise the time limit"])
    tt = {sec["id"]: [[None] * n for _ in range(DAYS)] for sec in secs}
    for (s, c, o, d, p, ln), v in X.items():
        if solver.value(v):
            for k in range(ln):
                tt[s][d][p + k] = {"s": c, "f": list(o)}
    return tt, solver.status_name(st), solver.wall_time


def generate(cfg, secs, subjects, faculty_ids, max_day=5, max_week=20, time_limit=10.0, limits=None):
    items, warn = layout(cfg)
    if warn:
        raise Infeasible(warn)
    why = diagnose(cfg, secs, subjects, faculty_ids, max_day, max_week, limits)
    if why:
        raise Infeasible(why)
    tt, statuses, secs_used = {}, [], 0.0
    comps = _components(secs, subjects)
    for comp in comps:
        part, status, wall = _solve(cfg, comp, subjects, max_day, max_week, time_limit, limits)
        tt.update(part)
        statuses.append(status)
        secs_used += wall
    if cfg.get("fill", True):  # every period must be filled: unused periods become Free Classes
        for g in tt.values():
            for row in g:
                for i, c in enumerate(row):
                    if c is None:
                        row[i] = {"s": FREE, "f": []}
    status = "OPTIMAL" if all(s == "OPTIMAL" for s in statuses) else "FEASIBLE"
    return tt, {"status": status, "seconds": round(secs_used, 3), "components": len(comps)}


def validate(cfg, tt, secs, subjects, max_day=5, max_week=20):
    """Independent checker used before publishing. Returns a list of human-readable issues."""
    issues, n = [], cfg["n"]
    gp, names = gap_after(layout(cfg)[0]), days_of(cfg)
    DAYS = len(names)
    byid = {s["id"]: s for s in secs}
    booked, ld, lw = defaultdict(list), defaultdict(int), defaultdict(int)
    for sid, grid in tt.items():
        for d in range(DAYS):
            for p in range(n):
                c = grid[d][p]
                if c:
                    for f in c["f"]:
                        booked[(f, d, p)].append(sid)
                        ld[(f, d)] += 1
                        lw[f] += 1
    for (f, d, p), ss in booked.items():
        if len(ss) > 1:
            names = " & ".join(_label(byid.get(i, {"id": i})) for i in ss)
            issues.append(f"Faculty clash: {f} in {names} on {names[d]} P{p + 1}")
    for f, w in lw.items():
        if w > max_week:
            issues.append(f"{f} exceeds weekly limit ({w}/{max_week})")
    for (f, d), w in ld.items():
        if w > max_day:
            issues.append(f"{f} exceeds daily limit on {names[d]} ({w}/{max_day})")
    for sec in secs:
        grid = tt.get(sec["id"]) or [[None] * n for _ in range(DAYS)]
        empty = sum(1 for d in range(DAYS) for c in grid[d] if c is None)
        if empty and cfg.get("fill", True):
            issues.append(f"{_label(sec)}: {empty} period(s) are not filled (use a subject or Free Class)")
        for sb in subjects:
            if not applies(sb, sec):
                continue
            got = sum(1 for d in range(DAYS) for c in grid[d] if c and c["s"] == sb["c"])
            if got != sb["w"]:
                issues.append(f"{_label(sec)} {sb['c']}: {got} of {sb['w']} weekly periods scheduled")
            if sb["t"] == "L":
                for d in range(DAYS):
                    ps = [p for p in range(n) if grid[d][p] and grid[d][p]["s"] == sb["c"]]
                    if ps and (len(ps) % 2 or any(b - a != 1 or gp.get(a) for a, b in zip(ps[::2], ps[1::2]))):
                        issues.append(f"{_label(sec)} {sb['c']} lab on {names[d]} is not in consecutive periods")
    return issues
