"""Timetable operations - the server is the single authority for validation: clashes, room clashes, shortfalls,
cell placement, drag & drop moves/swaps, nearest-slot search and room assignment.

A timetable is {class_id(str): [day][period] -> None | {"s": subject_id(str)|"FREE", "f": [faculty ids], "r": room_id|None}}."""
import copy
from dataclasses import dataclass, field
from typing import Optional

from .solver import FREE, days_of, gap_after, layout


@dataclass
class Ctx:
    cfg: dict
    classes: dict = field(default_factory=dict)   # id(str) -> {id,label,dept_id,year,strength,room_id}
    subjects: dict = field(default_factory=dict)  # id(str) -> {id,code,name,t,w,f:[str],joint,dept_id,year}
    faculty: dict = field(default_factory=dict)   # id(str) -> {id,abbr,name,max_day,max_week}
    rooms: dict = field(default_factory=dict)     # id(int) -> {id,name,type,capacity}

    @property
    def days(self):
        return days_of(self.cfg)

    @property
    def n(self):
        return self.cfg["n"]

    @property
    def gp(self):
        return gap_after(layout(self.cfg)[0])

    def lab(self, sid) -> bool:
        return self.subjects.get(sid, {}).get("t") == "L"

    def limit(self, fid):
        f = self.faculty.get(fid, {})
        return f.get("max_day", 5), f.get("max_week", 20)

    def fname(self, fid):
        return self.faculty.get(fid, {}).get("name", f"faculty {fid}")

    def clabel(self, cid):
        return self.classes.get(cid, {}).get("label", f"class {cid}")

    def subs_of(self, cid):
        c = self.classes[cid]
        return [s for s in self.subjects.values() if s["dept_id"] == c["dept_id"] and s["year"] == c["year"]]


def blank(ctx: Ctx):
    return {"s": FREE, "f": [], "r": None} if ctx.cfg.get("fill", True) else None


def empty_grid(ctx: Ctx):
    return [[blank(ctx) for _ in range(ctx.n)] for _ in ctx.days]


def is_free(c):
    return c is None or c["s"] == FREE


def block_list(row, ctx: Ctx):
    """[(start, span)] - labs pair up greedily from the left (two equal consecutive lab cells that do not cross a break)."""
    gp, out, p = ctx.gp, [], 0
    while p < len(row):
        c = row[p]
        if c and c["s"] != FREE and ctx.lab(c["s"]) and p + 1 < len(row) and row[p + 1] and row[p + 1]["s"] == c["s"] and not gp.get(p):
            out.append((p, 2))
            p += 2
        else:
            out.append((p, 1))
            p += 1
    return out


def block_at(row, p, ctx: Ctx):
    for s, sp in block_list(row, ctx):
        if s <= p < s + sp:
            return s, sp
    return p, 1


def issues(tt: dict, ctx: Ctx) -> dict:
    msgs, bad, fac, room = [], set(), {}, {}
    for cid, grid in tt.items():
        for d, row in enumerate(grid):
            for p, c in enumerate(row):
                if not c:
                    continue
                for f in c["f"]:
                    fac.setdefault((f, d, p), []).append(cid)
                if c.get("r"):
                    room.setdefault((c["r"], d, p), []).append(cid)
    names = ctx.days
    for (f, d, p), cs in fac.items():
        if len(cs) > 1:
            msgs.append(f"{ctx.fname(f)} is double-booked in {' & '.join(ctx.clabel(c) for c in cs)} on {names[d]} P{p + 1}")
            bad.update(f"{c}|{d}|{p}" for c in cs)
    for (r, d, p), cs in room.items():
        if len(cs) > 1:
            msgs.append(f"{ctx.rooms.get(r, {}).get('name', 'Room')} is used by {' & '.join(ctx.clabel(c) for c in cs)} on {names[d]} P{p + 1}")
            bad.update(f"{c}|{d}|{p}" for c in cs)
    for cid in ctx.classes:
        grid = tt.get(cid)
        if not grid:
            msgs.append(f"{ctx.clabel(cid)}: no timetable")
            continue
        flat = [c for row in grid for c in row]
        for sb in ctx.subs_of(cid):
            n = sum(1 for c in flat if c and c["s"] == sb["id"])
            if n != sb["w"]:
                msgs.append(f"{ctx.clabel(cid)} · {sb['code']}: {n} of {sb['w']} weekly periods scheduled")
        e = sum(1 for c in flat if c is None)
        if e and ctx.cfg.get("fill", True):
            msgs.append(f"{ctx.clabel(cid)}: {e} unfilled period(s)")
    load_d = {}
    for grid in tt.values():
        for d, row in enumerate(grid):
            for c in row:
                if c:
                    for f in c["f"]:
                        load_d[(f, d)] = load_d.get((f, d), 0) + 1
    for (f, d), n in load_d.items():
        if n > ctx.limit(f)[0]:
            msgs.append(f"{ctx.fname(f)} has {n} periods on {names[d]} (limit {ctx.limit(f)[0]})")
    return {"msgs": msgs, "bad": bad}


def pick_room(tt, ctx: Ctx, cid, d, p, ln, sid) -> Optional[int]:
    if not ctx.rooms:
        return None
    lab = ctx.lab(sid)
    used = {c["r"] for oid, g in tt.items() if oid != cid for k in range(ln) for c in [g[d][p + k]] if c and c.get("r")}
    strength = ctx.classes[cid].get("strength", 0)
    home = ctx.classes[cid].get("room_id")
    cands = [r for r in ctx.rooms.values() if (r["type"] == "lab") == lab and (lab or r["type"] in ("classroom", "hall"))]
    cands.sort(key=lambda r: (r["capacity"] < strength, r["id"] != home, r["capacity"]))
    for r in cands:
        if r["id"] not in used:
            return r["id"]
    return None


def assign_rooms(tt, ctx: Ctx):
    """Greedy, deterministic room allocation: labs get lab rooms, theory gets the class's home room when free."""
    for g in tt.values():
        for row in g:
            for c in row:
                if c:
                    c["r"] = None
    unplaced = []
    for d in range(len(ctx.days)):
        for p in range(ctx.n):
            for cid in sorted(tt, key=int):
                row = tt[cid][d]
                c = row[p]
                if not c or c["s"] == FREE or c.get("r"):
                    continue
                s0, sp = block_at(row, p, ctx)
                if s0 != p:
                    continue
                rid = pick_room(tt, ctx, cid, d, p, sp, c["s"])
                if rid is None:
                    unplaced.append(f"No free room for {ctx.clabel(cid)} {ctx.days[d]} P{p + 1}")
                for k in range(sp):
                    row[p + k]["r"] = rid
    return unplaced


def place_check(tt, ctx: Ctx, cid, d, p, sb, fs, own):
    """May subject `sb` (taught by faculty ids `fs`) start at (d, p)? `own` = periods of the block being replaced."""
    if not sb:
        return True, ""
    ln = 2 if sb["t"] == "L" else 1
    if p + ln > ctx.n or (ln == 2 and ctx.gp.get(p)):
        return False, "A lab needs two consecutive periods that do not cross a break."
    for k in range(ln):
        c = tt[cid][d][p + k]
        if c and not is_free(c) and (p + k) not in own:
            return False, f"Period {p + k + 1} already has a subject."
        for oid, g in tt.items():
            if oid == cid:
                continue
            o = g[d][p + k]
            if o and set(o["f"]) & set(fs):
                who = ", ".join(ctx.fname(x) for x in o["f"] if x in fs)
                return False, f"{who} already teaches {ctx.clabel(oid)} in period {p + k + 1}."
    for f in fs:
        cnt = sum(1 for oid, g in tt.items() for i, c in enumerate(g[d]) if c and f in c["f"] and not (oid == cid and i in own))
        if cnt + ln > ctx.limit(f)[0]:
            return False, f"{ctx.fname(f)} would exceed {ctx.limit(f)[0]} periods on {ctx.days[d]}."
    return True, ""


def set_cell(tt, ctx: Ctx, cid, d, p, sid, faculty_ids=None, room_id=None):
    """Set one cell (a subject id, 'FREE' or None to clear). Returns (ok, message). Mutates tt only when ok."""
    if cid not in tt or not (0 <= d < len(ctx.days)) or not (0 <= p < ctx.n):
        return False, "Unknown class, day or period."
    row = tt[cid][d]
    s0, span = block_at(row, p, ctx)
    own = set(range(s0, s0 + span))
    if sid in (None, "", FREE):
        for k in own:
            row[k] = blank(ctx)
        return True, "Cleared."
    sb = ctx.subjects.get(sid)
    if not sb or sb not in ctx.subs_of(cid):
        return False, "That subject is not taught to this class."
    fs = list(sb["f"]) if sb.get("joint") else [str(x) for x in (faculty_ids or sb["f"][:1])]
    if not sb.get("joint") and (len(fs) != 1 or fs[0] not in sb["f"]):
        return False, "Choose one eligible teacher of this subject."
    ok, msg = place_check(tt, ctx, cid, d, s0, sb, fs, own)
    if not ok:
        return False, msg
    for k in own:
        row[k] = blank(ctx)
    ln = 2 if sb["t"] == "L" else 1
    rid = room_id if room_id else None
    if rid is None:
        rid = pick_room(tt, ctx, cid, d, s0, ln, sid)
    for k in range(ln):
        row[s0 + k] = {"s": sid, "f": fs, "r": rid}
    return True, "Updated."


def move_check(tt, ctx: Ctx, cid, sd, sp, td, tp):
    """Drag & drop: move a block onto free periods, or swap two blocks of equal length. Returns dict(ok, msg, rows, to)."""
    no = lambda m: {"ok": False, "msg": m}  # noqa: E731
    if cid not in tt:
        return no("Unknown class")
    rows = tt[cid]
    if not (0 <= sd < len(rows) and 0 <= td < len(rows) and 0 <= sp < ctx.n and 0 <= tp < ctx.n):
        return no("That day or period does not exist.")
    s0, ln = block_at(rows[sd], sp, ctx)
    t0, tl = block_at(rows[td], tp, ctx)
    src, tgt = rows[sd][s0], rows[td][t0]
    if sd == td and s0 == t0:
        return no("Same place")
    if is_free(src) and is_free(tgt):
        return no("Both are free classes")
    H = copy.deepcopy(rows)
    placed = []

    def put(d, p, c, n):
        for k in range(n):
            H[d][p + k] = copy.deepcopy(c) if c else blank(ctx)
            if c:
                H[d][p + k]["r"] = None

    if tl == ln:
        put(sd, s0, tgt, ln)
        put(td, t0, src, ln)
        if not is_free(src):
            placed.append((td, t0, src, ln))
        if not is_free(tgt):
            placed.append((sd, s0, tgt, ln))
        to = t0
    elif is_free(tgt) and tl == 1 and ln > 1:
        for k in range(ln):
            if tp + k >= ctx.n or not is_free(rows[td][tp + k]):
                return no("Not enough free periods there for this lab")
        put(sd, s0, None, ln)
        put(td, tp, src, ln)
        placed.append((td, tp, src, ln))
        to = tp
    else:
        return no("Drop on a free class or on a period of the same length")
    for d, p, c, n in placed:
        if p + n > ctx.n or (n == 2 and ctx.gp.get(p)):
            return no("A lab cannot cross a break")
    before = issues(tt, ctx)
    trial = dict(tt)
    trial[cid] = H
    after = issues(trial, ctx)
    new = [m for m in after["msgs"] if m not in before["msgs"] and ("double-booked" in m or "has " in m and "limit" in m)]
    if new:
        return no(new[0])
    # rooms for the moved blocks
    for d, p, c, n in placed:
        rid = pick_room(trial, ctx, cid, d, p, n, c["s"])
        for k in range(n):
            H[d][p + k]["r"] = rid
    return {"ok": True, "msg": "", "rows": H, "to": [td, to]}


def nearest_slot(tt, ctx: Ctx, cid, sd, sp):
    """Closest valid drop target for a block (used by 'fix automatically')."""
    cand = sorted(((abs(d - sd) * 10 + abs(p - sp), d, p) for d in range(len(ctx.days)) for p in range(ctx.n) if (d, p) != (sd, sp)))
    for _, d, p in cand:
        r = move_check(tt, ctx, cid, sd, sp, d, p)
        if r["ok"] and is_free(tt[cid][d][p]):
            return r
    return None
