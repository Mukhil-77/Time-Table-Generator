"""report-service: dashboard analytics, workload / room utilisation reports and PDF / Excel exports."""
from collections import Counter
from datetime import date
from typing import Optional

from fastapi import Depends, Header, HTTPException, Query
from fastapi.responses import Response

from tt_common.app import create_service_app
from tt_common.clients import call
from tt_common.db import make_engine
from tt_common.security import Principal, current_user

from . import export

engine = make_engine("report")
app = create_service_app("report", "Timetable Platform - Report Service", engine)
FREE = "FREE"
ROM = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI"}


def raw_auth(authorization: Optional[str] = Header(None)):
    return authorization


def pick_timetable(token, tid: Optional[int]):
    if tid:
        return call("schedule", f"/timetables/{tid}", token).json()
    items = call("schedule", "/timetables", token, params={"size": 50}).json()["items"]
    chosen = next((t for t in items if t["status"] == "published"), items[0] if items else None)
    return call("schedule", f"/timetables/{chosen['id']}", token).json() if chosen else None


def tally(tt: dict, days: int, n: int):
    c = Counter()
    fac, room = Counter(), Counter()
    busy = {}
    for grid in tt.values():
        for d, row in enumerate(grid):
            for cell in row:
                if not cell:
                    continue
                c["free" if cell["s"] == FREE else "taught"] += 1
                if cell["s"] != FREE:
                    for f in cell["f"]:
                        fac[f] += 1
                        busy[(f, d)] = busy.get((f, d), 0) + 1
                    if cell.get("r"):
                        room[cell["r"]] += 1
    return c, fac, room, busy


@app.get("/dashboard", tags=["reports"])
def dashboard(tid: Optional[int] = None, token=Depends(raw_auth), _: Principal = Depends(current_user)):
    snap = call("academic", "/snapshot", token).json()
    cfg = call("schedule", "/config", token).json()
    t = pick_timetable(token, tid)
    days, n = len(cfg["days"]), cfg["n"]
    subj = {str(s["id"]): s for s in snap["subjects"]}
    out = {"counts": {k: len(snap[k]) for k in ("departments", "classes", "faculty", "subjects", "rooms")}, "timetable": None,
           "workload": {"lectures": 0, "labs": 0, "free": 0, "total": 0}, "rooms": [], "faculty": [], "substitutions": [], "checks": {}}
    today = date.today().isoformat()
    subs = call("schedule", "/substitutions", token, params={"date": today, "size": 20}).json()["items"]
    fmap = {f["id"]: f for f in snap["faculty"]}
    out["substitutions"] = [{**s, "original": fmap.get(s["original_faculty_id"], {}).get("name", "?"), "substitute": fmap.get(s["substitute_faculty_id"], {}).get("name", "?")} for s in subs]
    if not t:
        return out
    tt = t["tt"]
    for grid in tt.values():
        for row in grid:
            for cell in row:
                if cell:
                    k = "free" if cell["s"] == FREE else ("labs" if subj.get(cell["s"], {}).get("type") == "L" else "lectures")
                    out["workload"][k] += 1
    out["workload"]["total"] = sum(out["workload"][k] for k in ("lectures", "labs", "free"))
    _, fac, room, _b = tally(tt, days, n)
    slots = days * n * max(1, len(tt))
    out["rooms"] = sorted([{"id": r["id"], "name": r["name"], "type": r["type"], "pct": round(100 * room.get(r["id"], 0) / (days * n))} for r in snap["rooms"]], key=lambda x: -x["pct"])
    out["faculty"] = sorted([{"id": f["id"], "name": f["name"], "abbr": f["abbr"], "periods": fac.get(str(f["id"]), 0), "max_week": f["max_week"]} for f in snap["faculty"]], key=lambda x: -x["periods"])[:8]
    msgs = t["issues"]
    out["timetable"] = {"id": t["id"], "name": t["name"], "status": t["status"], "rev": t["rev"], "issues": len(msgs), "updated_at": t["updated_at"]}
    out["checks"] = {"class": not any("weekly periods" in m or "unfilled" in m or "no timetable" in m for m in msgs),
                     "faculty": not any("double-booked" in m for m in msgs), "room": not any("is used by" in m for m in msgs),
                     "workload": not any("limit" in m for m in msgs)}
    return out


@app.get("/workload", tags=["reports"])
def workload(tid: Optional[int] = None, token=Depends(raw_auth), _: Principal = Depends(current_user)):
    snap = call("academic", "/snapshot", token).json()
    cfg = call("schedule", "/config", token).json()
    t = pick_timetable(token, tid)
    days, n = len(cfg["days"]), cfg["n"]
    _, fac, _r, busy = tally(t["tt"] if t else {}, days, n)
    rows = []
    for f in snap["faculty"]:
        per = [busy.get((str(f["id"]), d), 0) for d in range(days)]
        total = fac.get(str(f["id"]), 0)
        rows.append({"id": f["id"], "abbr": f["abbr"], "name": f["name"], "dept_id": f["dept_id"], "periods": total, "max_week": f["max_week"],
                     "free_slots": days * n - total, "busiest_day": cfg["days"][per.index(max(per))] if total else None, "busiest_count": max(per) if per else 0})
    return {"timetable_id": t["id"] if t else None, "items": sorted(rows, key=lambda r: -r["periods"])}


@app.get("/rooms", tags=["reports"])
def rooms(tid: Optional[int] = None, token=Depends(raw_auth), _: Principal = Depends(current_user)):
    snap = call("academic", "/snapshot", token).json()
    cfg = call("schedule", "/config", token).json()
    t = pick_timetable(token, tid)
    _c, _f, room, _b = tally(t["tt"] if t else {}, len(cfg["days"]), cfg["n"])
    cap = len(cfg["days"]) * cfg["n"]
    return {"timetable_id": t["id"] if t else None, "items": [{"id": r["id"], "name": r["name"], "type": r["type"], "used": room.get(r["id"], 0), "capacity": cap, "pct": round(100 * room.get(r["id"], 0) / cap)} for r in snap["rooms"]]}


def display_inputs(snap: dict, t: dict):
    """Translate id-based timetable data into the code / abbreviation form the PDF and Excel writers print."""
    deps = {d["id"]: d for d in snap["departments"]}
    fac = {str(f["id"]): f for f in snap["faculty"]}
    sub = {str(s["id"]): s for s in snap["subjects"]}
    cfg = dict(t["config"])
    col = {**cfg.get("college", {})}
    secs = [{"id": str(c["id"]), "dept": deps[c["dept_id"]]["code"], "year": c["year"], "sec": c["section"], "hall": c["hall"], "mentor": c["mentor"], "ys": c["semester_text"],
             "label": f"{deps[c['dept_id']]['code']} {ROM.get(c['year'], c['year'])}" + (f"-{c['section']}" if c["section"] else "")} for c in snap["classes"]]
    subjects = [{"c": s["code"], "n": s["name"], "t": s["type"], "cat": s["category"], "w": s["hours"], "cr": s["credits"], "joint": s["joint"], "dept": deps[s["dept_id"]]["code"],
                 "year": s["year"], "f": [fac[str(i)]["abbr"] for i in s["faculty_ids"] if str(i) in fac]} for s in snap["subjects"]]
    faculty = [[f["abbr"], f["name"], deps.get(f["dept_id"], {}).get("code", "")] for f in snap["faculty"]]
    tt = {}
    for cid, grid in t["tt"].items():
        tt[cid] = [[None if c is None else ({"s": FREE, "f": []} if c["s"] == FREE else {"s": sub.get(c["s"], {"code": "?"}).get("code", "?"), "f": [fac.get(f, {"abbr": "?"})["abbr"] for f in c["f"]]})
                    for c in row] for row in grid]
    return cfg, col, secs, tt, subjects, faculty, fac


@app.get("/export/{fmt}", tags=["exports"])
def export_file(fmt: str, tid: Optional[int] = None, kind: str = "class", ids: str = "", token=Depends(raw_auth), _: Principal = Depends(current_user)):
    if fmt not in ("pdf", "xlsx") or kind not in ("class", "faculty"):
        raise HTTPException(400, "fmt must be pdf or xlsx and kind must be class or faculty")
    snap = call("academic", "/snapshot", token).json()
    t = pick_timetable(token, tid)
    if not t:
        raise HTTPException(404, "No timetable to export yet - generate one first")
    cfg, col, secs, tt, subjects, faculty, fac = display_inputs(snap, t)
    want = [x for x in ids.split(",") if x.strip()]
    sel = [fac[x]["abbr"] for x in want if x in fac] if kind == "faculty" else want
    fn = export.to_pdf if fmt == "pdf" else export.to_xlsx
    data = fn(cfg, col, secs, tt, subjects, faculty, kind, sel or None)
    mime = "application/pdf" if fmt == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(data, media_type=mime, headers={"Content-Disposition": f'attachment; filename="timetable-{kind}.{fmt}"'})
