"""schedule-service: timetable configuration, versions, generation (CP-SAT), validation, drag & drop edits,
room assignment, publishing and substitutions."""
import copy
import re
import time
from datetime import date as Date, datetime, timezone
from typing import Optional

from fastapi import Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field as PField, field_validator
from sqlalchemy import JSON, Column, UniqueConstraint, func
from sqlmodel import Field, Session, SQLModel, select

from tt_common.app import create_service_app
from tt_common.clients import audit, call
from tt_common.crud import crud_router
from tt_common.db import make_engine, session_dep
from tt_common.security import Principal, current_user, require

from . import ops, solver
from .ops import Ctx

engine = make_engine("schedule")
get_session = session_dep(engine)
ALLD = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
ROM = {1: "I", 2: "II", 3: "III", 4: "IV", 5: "V", 6: "VI"}
now = lambda: datetime.now(timezone.utc)  # noqa: E731
DEFAULT_CFG = {"start": "09:00", "dur": 50, "durs": [], "n": 7, "days": ALLD[:6], "fill": True, "autoEnd": True, "end": "16:00", "note": "",
               "breaks": [{"name": "Morning Break", "after": 2, "mins": 15}, {"name": "Lunch Break", "after": 4, "mins": 45}],
               "college": {"name": "Your College Name", "addr": "", "ay": "", "wef": ""}}


class Setting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: dict = Field(default_factory=dict, sa_column=Column(JSON))


class Timetable(SQLModel, table=True):
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(index=True)
    name: str = Field(max_length=120)
    academic_year: str = ""
    term: str = ""
    status: str = Field(default="draft", index=True)  # draft | published
    rev: int = 1
    created_by: str = ""
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)
    data: dict = Field(default_factory=dict, sa_column=Column(JSON))     # {"tt": {...}}
    stats: dict = Field(default_factory=dict, sa_column=Column(JSON))
    config: dict = Field(default_factory=dict, sa_column=Column(JSON))   # config snapshot this timetable was built with


class SubstitutionBase(SQLModel):
    date: str = Field(index=True)
    class_id: int
    period: int = Field(ge=1, le=12)
    subject_id: Optional[int] = None
    original_faculty_id: int
    substitute_faculty_id: int
    reason: str = ""
    status: str = "pending"  # pending | approved | rejected | completed

    @field_validator("status")
    @classmethod
    def _st(cls, v):
        if v not in ("pending", "approved", "rejected", "completed"):
            raise ValueError("Status must be pending, approved, rejected or completed")
        return v


class Substitution(SubstitutionBase, table=True):
    __table_args__ = (UniqueConstraint("tenant_id", "date", "class_id", "period"),)
    id: Optional[int] = Field(default=None, primary_key=True)
    tenant_id: int = Field(index=True)


app = create_service_app("schedule", "Timetable Platform - Schedule Service", engine)


# ----------------------------------------------------------------------------- config
class Brk(BaseModel):
    name: str = PField(min_length=1, max_length=40)
    after: int = PField(ge=1, le=11)
    mins: int = PField(ge=1, le=180)


class College(BaseModel):
    name: str = ""
    addr: str = ""
    ay: str = ""
    wef: str = ""


class ConfigIn(BaseModel):
    start: str
    dur: int = PField(ge=20, le=180)
    durs: list[int] = []
    n: int = PField(ge=1, le=12)
    days: list[str]
    fill: bool = True
    autoEnd: bool = True
    end: str = "16:00"
    note: str = ""
    breaks: list[Brk] = []
    college: College = College()

    @field_validator("start", "end")
    @classmethod
    def _t(cls, v):
        if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", v):
            raise ValueError("Time must be HH:MM")
        return v

    @field_validator("days")
    @classmethod
    def _d(cls, v):
        v = [d for d in ALLD if d in v]
        if not v:
            raise ValueError("Pick at least one working day")
        return v


def load_cfg(s: Session, tid: int) -> dict:
    row = s.get(Setting, f"config:{tid}")
    return {**DEFAULT_CFG, **(row.value if row else {})}


@app.get("/config", tags=["config"])
def get_config(u: Principal = Depends(current_user), s: Session = Depends(get_session)):
    cfg = load_cfg(s, u.tenant_id)
    items = solver.layout(cfg)[0]
    return {**cfg, "layout": items, "closing": solver.hhmm(items[-1]["e"]) if items else cfg["start"]}


@app.put("/config", tags=["config"])
def put_config(body: ConfigIn, u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    cfg = body.model_dump()
    items, warn = solver.layout(cfg)
    if warn:
        raise HTTPException(422, "; ".join(warn))
    row = s.get(Setting, f"config:{u.tenant_id}") or Setting(key=f"config:{u.tenant_id}")
    row.value = cfg
    s.add(row)
    s.commit()
    audit(u, "schedule", "update", "Config", f"config:{u.tenant_id}", f"{cfg['n']} periods, {len(cfg['days'])} days")
    return {**cfg, "layout": items, "closing": solver.hhmm(items[-1]["e"])}


# ----------------------------------------------------------------------------- context from master data
_snap: dict = {}  # tenant id -> (timestamp, snapshot)


def raw_auth(authorization: Optional[str] = Header(None)):
    return authorization


def snapshot(token, tid: int):
    hit = _snap.get(tid)
    if hit and time.time() - hit[0] < 2:  # tiny per-workspace TTL cache: drag & drop validates many cells
        return hit[1]
    v = call("academic", "/snapshot", token, tenant=tid).json()
    _snap[tid] = (time.time(), v)
    return v


def build_ctx(snap: dict, cfg: dict) -> Ctx:
    deps = {d["id"]: d for d in snap["departments"]}
    ctx = Ctx(cfg=cfg)
    for c in snap["classes"]:
        d = deps.get(c["dept_id"], {"code": "?"})
        ctx.classes[str(c["id"])] = {"id": c["id"], "dept_id": c["dept_id"], "year": c["year"], "strength": c["strength"], "room_id": c["room_id"],
                                     "label": f"{d['code']} {ROM.get(c['year'], c['year'])}" + (f"-{c['section']}" if c["section"] else "")}
    for x in snap["subjects"]:
        ctx.subjects[str(x["id"])] = {"id": str(x["id"]), "code": x["code"], "name": x["name"], "t": x["type"], "w": x["hours"], "joint": x["joint"],
                                      "f": [str(i) for i in x["faculty_ids"]], "dept_id": x["dept_id"], "year": x["year"]}
    for f in snap["faculty"]:
        ctx.faculty[str(f["id"])] = {"id": f["id"], "abbr": f["abbr"], "name": f["name"], "max_day": f["max_day"], "max_week": f["max_week"]}
    ctx.rooms = {r["id"]: r for r in snap["rooms"]}
    return ctx


def solver_inputs(ctx: Ctx):
    secs = [{"id": cid, "dept": c["dept_id"], "year": c["year"], "label": c["label"]} for cid, c in ctx.classes.items()]
    subs = [{"c": sid, "n": x["name"], "t": x["t"], "w": x["w"], "f": x["f"], "dept": x["dept_id"], "year": x["year"], "joint": x["joint"]} for sid, x in ctx.subjects.items()]
    limits = {fid: (f["max_day"], f["max_week"]) for fid, f in ctx.faculty.items()}
    return secs, subs, list(ctx.faculty), limits


def ctx_for(t: Timetable, token, s: Session) -> Ctx:
    return build_ctx(snapshot(token, t.tenant_id), t.config or load_cfg(s, t.tenant_id))


def meta(t: Timetable) -> dict:
    return {"id": t.id, "name": t.name, "academic_year": t.academic_year, "term": t.term, "status": t.status, "rev": t.rev, "created_by": t.created_by,
            "created_at": t.created_at, "updated_at": t.updated_at, "stats": t.stats}


def get_tt(s: Session, tid: int, u: Principal, editable=False) -> Timetable:
    t = s.get(Timetable, tid)
    if not t or t.tenant_id != u.tenant_id:  # other workspaces' timetables do not exist for you
        raise HTTPException(404, "Timetable not found")
    if editable and t.status == "published":
        raise HTTPException(409, "A published timetable cannot be edited - unpublish it or clone it first")
    return t


def save(s: Session, t: Timetable, tt: dict):
    t.data = {"tt": tt}
    t.rev += 1
    t.updated_at = now()
    s.add(t)
    s.commit()
    s.refresh(t)


def check_rev(t: Timetable, rev: Optional[int]):
    if rev is not None and rev != t.rev:
        raise HTTPException(409, "This timetable was changed by someone else - reload and try again")


# ----------------------------------------------------------------------------- timetables
class NewTT(BaseModel):
    name: str = PField(default="Timetable", min_length=1, max_length=120)
    academic_year: str = ""
    term: str = ""


class GenIn(NewTT):
    time_limit: float = PField(default=10, ge=1, le=120)
    replace_id: Optional[int] = None  # regenerate this draft in place ("Auto Arrange")


class Patch(BaseModel):
    name: Optional[str] = None
    academic_year: Optional[str] = None
    term: Optional[str] = None


@app.get("/timetables", tags=["timetables"])
def list_timetables(q: str = "", status: str = "", page: int = Query(1, ge=1), size: int = Query(25, ge=1, le=200),
                    u: Principal = Depends(current_user), s: Session = Depends(get_session)):
    stmt = select(Timetable).where(Timetable.tenant_id == u.tenant_id)
    if q:
        stmt = stmt.where(Timetable.name.ilike(f"%{q}%"))
    if status:
        stmt = stmt.where(Timetable.status == status)
    total = s.exec(select(func.count()).select_from(stmt.subquery())).one()
    rows = s.exec(stmt.order_by(Timetable.id.desc()).offset((page - 1) * size).limit(size)).all()
    return {"items": [meta(t) for t in rows], "total": total, "page": page, "size": size}


@app.get("/timetables/{tid}", tags=["timetables"])
def get_timetable(tid: int, token=Depends(raw_auth), u: Principal = Depends(current_user), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u)
    ctx = ctx_for(t, token, s)
    iss = ops.issues(t.data.get("tt", {}), ctx)
    return {**meta(t), "config": t.config, "tt": t.data.get("tt", {}), "issues": iss["msgs"], "bad": sorted(iss["bad"])}


@app.post("/timetables", status_code=201, tags=["timetables"])
def create_timetable(body: NewTT, token=Depends(raw_auth), u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    cfg = load_cfg(s, u.tenant_id)
    ctx = build_ctx(snapshot(token, u.tenant_id), cfg)
    t = Timetable(**body.model_dump(), tenant_id=u.tenant_id, created_by=u.name, config=cfg, data={"tt": {cid: ops.empty_grid(ctx) for cid in ctx.classes}})
    s.add(t)
    s.commit()
    s.refresh(t)
    audit(u, "schedule", "create", "Timetable", t.id, t.name)
    return meta(t)


@app.post("/timetables/generate", status_code=201, tags=["timetables"])
def generate(body: GenIn, token=Depends(raw_auth), u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    cfg = load_cfg(s, u.tenant_id)
    ctx = build_ctx(snapshot(token, u.tenant_id), cfg)
    if not ctx.classes:
        raise HTTPException(422, "Add at least one class before generating a timetable")
    secs, subs, fids, limits = solver_inputs(ctx)
    try:
        tt, stats = solver.generate(cfg, secs, subs, fids, 5, 20, body.time_limit, limits)
    except solver.Infeasible as e:
        raise HTTPException(422, "No valid timetable: " + "; ".join(e.reasons))
    stats["unplaced_rooms"] = ops.assign_rooms(tt, ctx)
    if body.replace_id:
        t = get_tt(s, body.replace_id, u, editable=True)
        t.config, t.stats = cfg, stats
        save(s, t, tt)
    else:
        t = Timetable(tenant_id=u.tenant_id, name=body.name, academic_year=body.academic_year, term=body.term, created_by=u.name, config=cfg, stats=stats, data={"tt": tt})
        s.add(t)
        s.commit()
        s.refresh(t)
    audit(u, "schedule", "generate", "Timetable", t.id, f"{t.name} ({stats['status']})")
    return {**meta(t), "issues": ops.issues(tt, ctx)["msgs"]}


@app.patch("/timetables/{tid}", tags=["timetables"])
def patch_timetable(tid: int, body: Patch, u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u)
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            setattr(t, k, v)
    s.add(t)
    s.commit()
    s.refresh(t)
    audit(u, "schedule", "update", "Timetable", t.id, t.name)
    return meta(t)


@app.delete("/timetables/{tid}", status_code=204, tags=["timetables"])
def delete_timetable(tid: int, u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u, editable=True)
    s.delete(t)
    s.commit()
    audit(u, "schedule", "delete", "Timetable", tid, t.name)


@app.post("/timetables/{tid}/clone", status_code=201, tags=["timetables"])
def clone_timetable(tid: int, u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u)
    c = Timetable(tenant_id=u.tenant_id, name=f"{t.name} (copy)", academic_year=t.academic_year, term=t.term, created_by=u.name, config=t.config, stats=t.stats, data=copy.deepcopy(t.data))
    s.add(c)
    s.commit()
    s.refresh(c)
    audit(u, "schedule", "create", "Timetable", c.id, c.name)
    return meta(c)


@app.post("/timetables/{tid}/validate", tags=["timetables"])
def validate(tid: int, token=Depends(raw_auth), u: Principal = Depends(current_user), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u)
    iss = ops.issues(t.data.get("tt", {}), ctx_for(t, token, s))
    return {"valid": not iss["msgs"], "issues": iss["msgs"], "bad": sorted(iss["bad"])}


@app.post("/timetables/{tid}/publish", tags=["timetables"])
def publish(tid: int, token=Depends(raw_auth), u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u)
    iss = ops.issues(t.data.get("tt", {}), ctx_for(t, token, s))["msgs"]
    if iss:
        raise HTTPException(422, f"Cannot publish: {len(iss)} issue(s). First: {iss[0]}")
    for o in s.exec(select(Timetable).where(Timetable.status == "published", Timetable.tenant_id == u.tenant_id)).all():
        o.status = "draft"
        s.add(o)
    t.status = "published"
    t.updated_at = now()
    s.add(t)
    s.commit()
    audit(u, "schedule", "publish", "Timetable", t.id, t.name)
    return meta(t)


@app.post("/timetables/{tid}/unpublish", tags=["timetables"])
def unpublish(tid: int, u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u)
    t.status = "draft"
    s.add(t)
    s.commit()
    audit(u, "schedule", "unpublish", "Timetable", t.id, t.name)
    return meta(t)


@app.post("/timetables/{tid}/sync", tags=["timetables"])
def sync(tid: int, token=Depends(raw_auth), u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    """Add blank grids for new classes, drop deleted ones (after master data changed)."""
    t = get_tt(s, tid, u, editable=True)
    ctx = ctx_for(t, token, s)
    tt = {cid: g for cid, g in t.data.get("tt", {}).items() if cid in ctx.classes}
    for cid in ctx.classes:
        tt.setdefault(cid, ops.empty_grid(ctx))
    save(s, t, tt)
    return meta(t)


class CellIn(BaseModel):
    class_id: int
    day: int = PField(ge=0, le=6)
    period: int = PField(ge=0, le=11)
    subject_id: Optional[int | str] = None  # None / "FREE" clears the period
    faculty_ids: Optional[list[int]] = None
    room_id: Optional[int] = None
    rev: Optional[int] = None


@app.put("/timetables/{tid}/cell", tags=["editing"])
def put_cell(tid: int, body: CellIn, token=Depends(raw_auth), u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u, editable=True)
    check_rev(t, body.rev)
    ctx = ctx_for(t, token, s)
    tt = copy.deepcopy(t.data.get("tt", {}))
    cid = str(body.class_id)
    sid = None if body.subject_id in (None, "", "FREE") else str(body.subject_id)
    ok, msg = ops.set_cell(tt, ctx, cid, body.day, body.period, sid, [str(x) for x in body.faculty_ids] if body.faculty_ids else None, body.room_id)
    if not ok:
        raise HTTPException(422, msg)
    save(s, t, tt)
    audit(u, "schedule", "edit", "Timetable", t.id, f"{ctx.clabel(cid)} {ctx.days[body.day]} P{body.period + 1}")
    return {"class_id": cid, "rows": tt[cid], "rev": t.rev}


class MoveIn(BaseModel):
    class_id: int
    src: list[int] = PField(min_length=2, max_length=2)  # [day, period]
    dst: list[int] = PField(min_length=2, max_length=2)
    dry_run: bool = False
    auto: bool = False  # on conflict, move to the nearest valid slot instead
    rev: Optional[int] = None


@app.post("/timetables/{tid}/move", tags=["editing"])
def move(tid: int, body: MoveIn, token=Depends(raw_auth), u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u, editable=True)
    check_rev(t, body.rev)
    ctx = ctx_for(t, token, s)
    tt = copy.deepcopy(t.data.get("tt", {}))
    cid = str(body.class_id)
    r = ops.move_check(tt, ctx, cid, body.src[0], body.src[1], body.dst[0], body.dst[1])
    auto_used = False
    if not r["ok"] and body.auto:
        near = ops.nearest_slot(tt, ctx, cid, body.src[0], body.src[1])
        if near:
            r, auto_used = near, True
    if body.dry_run:
        return {"ok": r["ok"], "message": r.get("msg", ""), "to": r.get("to")}
    if not r["ok"]:
        raise HTTPException(422, r["msg"])
    tt[cid] = r["rows"]
    save(s, t, tt)
    audit(u, "schedule", "move", "Timetable", t.id, f"{ctx.clabel(cid)} {ctx.days[body.src[0]]} P{body.src[1] + 1} -> {ctx.days[r['to'][0]]} P{r['to'][1] + 1}")
    return {"ok": True, "class_id": cid, "rows": tt[cid], "rev": t.rev, "to": r["to"], "auto": auto_used}


@app.post("/timetables/{tid}/assign-rooms", tags=["editing"])
def reassign_rooms(tid: int, token=Depends(raw_auth), u: Principal = Depends(require("admin", "coordinator")), s: Session = Depends(get_session)):
    t = get_tt(s, tid, u, editable=True)
    ctx = ctx_for(t, token, s)
    tt = copy.deepcopy(t.data.get("tt", {}))
    unplaced = ops.assign_rooms(tt, ctx)
    save(s, t, tt)
    return {"rev": t.rev, "unplaced": unplaced}


# ----------------------------------------------------------------------------- substitutions
def prep_sub(d: dict, o, s: Session, u: Principal) -> dict:
    full = {**(o.model_dump() if o else {}), **d}
    try:
        day = Date.fromisoformat(full["date"])
    except Exception:
        raise HTTPException(422, "Date must be YYYY-MM-DD")
    if full["original_faculty_id"] == full["substitute_faculty_id"]:
        raise HTTPException(422, "The substitute must be a different faculty member")
    cfg = load_cfg(s, u.tenant_id)
    snap = snapshot(u.raw, u.tenant_id)  # every id must belong to the caller's own workspace
    if full["class_id"] not in {c["id"] for c in snap["classes"]}:
        raise HTTPException(422, "Unknown class")
    fac_ids = {f["id"] for f in snap["faculty"]}
    if full["original_faculty_id"] not in fac_ids or full["substitute_faculty_id"] not in fac_ids:
        raise HTTPException(422, "Unknown faculty member")
    if full.get("subject_id") is not None and full["subject_id"] not in {x["id"] for x in snap["subjects"]}:
        raise HTTPException(422, "Unknown subject")
    name = ALLD[day.weekday()]
    if name not in cfg["days"]:
        raise HTTPException(422, f"{full['date']} is a {name}, which is not a working day")
    if full["period"] > cfg["n"]:
        raise HTTPException(422, f"There are only {cfg['n']} periods a day")
    clash = s.exec(select(Substitution).where(Substitution.tenant_id == u.tenant_id, Substitution.date == full["date"], Substitution.period == full["period"],
                                              Substitution.substitute_faculty_id == full["substitute_faculty_id"],
                                              Substitution.status.in_(["pending", "approved"]))).all()
    if any(not o or c.id != o.id for c in clash):
        raise HTTPException(422, "That substitute already covers another class in this period")
    pub = s.exec(select(Timetable).where(Timetable.status == "published", Timetable.tenant_id == u.tenant_id)).first()
    if pub:
        tt = pub.data.get("tt", {})
        di, pi = pub.config.get("days", cfg["days"]).index(name) if name in pub.config.get("days", cfg["days"]) else None, full["period"] - 1
        if di is not None:
            cell = (tt.get(str(full["class_id"])) or [[]])[di][pi] if tt.get(str(full["class_id"])) else None
            if cell and str(full["original_faculty_id"]) not in cell["f"] and cell["s"] != "FREE":
                raise HTTPException(422, "The original faculty member does not teach this class in that period")
            for g in tt.values():
                c2 = g[di][pi]
                if c2 and str(full["substitute_faculty_id"]) in c2["f"]:
                    raise HTTPException(422, "The substitute is already teaching in that period")
    return d


app.include_router(crud_router(table=Substitution, base=SubstitutionBase, prefix="/substitutions", tag="Substitution", service="schedule", session_dep=get_session,
                               search=("reason", "date"), filters=("date", "status", "class_id", "original_faculty_id", "substitute_faculty_id"),
                               default_sort="date", prepare=prep_sub, label=lambda x: f"{x.date} P{x.period}"))
