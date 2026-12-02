"""Generic CRUD router factory: list (search / filter / sort / paginate), get, create, update, delete, bulk delete.
Gives every entity the same validated, audited, permission-checked REST API."""
from typing import Any, Callable, Optional, Type

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ValidationError, create_model
from sqlalchemy import String, cast, func, or_
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from .clients import audit
from .security import Principal, require


def _pytype(table, field: str):
    ann = table.model_fields[field].annotation
    args = [a for a in getattr(ann, "__args__", ()) if a is not type(None)]
    t = args[0] if args else ann
    return t if t in (int, bool, float) else str


def partial(model: Type[BaseModel], name: str):
    fields = {k: (Optional[f.annotation], None) for k, f in model.model_fields.items()}
    return create_model(name, **fields)


class Bulk(BaseModel):
    ids: list[int]


def crud_router(*, table, base, prefix: str, tag: str, service: str, session_dep: Callable, read=("admin", "coordinator", "faculty"),
                write=("admin", "coordinator"), search: tuple = (), filters: tuple = (), default_sort: str = "id",
                prepare: Optional[Callable[[dict, Any, Session], dict]] = None, out: Optional[Callable[[Any], dict]] = None,
                label: Optional[Callable[[Any], str]] = None, protect: Optional[Callable[[Any, Session], Optional[str]]] = None) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])
    Patch = partial(base, f"{table.__name__}Patch")
    to_out = out or (lambda o: o.model_dump())
    name = label or (lambda o: str(getattr(o, "name", None) or getattr(o, "code", None) or o.id))
    can_read, can_write = require(*read), require(*write)

    def _conflict(e: IntegrityError):
        msg = str(getattr(e, "orig", e)).lower()
        if "unique" in msg or "duplicate" in msg:
            return HTTPException(409, f"A {tag.lower()} with the same unique value already exists")
        return HTTPException(409, f"This {tag.lower()} is in use or references something that does not exist")

    @router.get("")
    def list_items(request: Request, q: str = "", sort: str = default_sort, order: str = "asc", page: int = Query(1, ge=1),
                   size: int = Query(25, ge=1, le=500), s: Session = Depends(session_dep), _: Principal = Depends(can_read)):
        stmt = select(table)
        if q and search:
            stmt = stmt.where(or_(*[cast(getattr(table, c), String).ilike(f"%{q}%") for c in search]))
        for f in filters:
            v = request.query_params.get(f)
            if v not in (None, ""):
                col = getattr(table, f)
                py = _pytype(table, f)
                stmt = stmt.where(col == ((v.lower() in ("1", "true")) if py is bool else py(v)))
        total = s.exec(select(func.count()).select_from(stmt.subquery())).one()
        col = getattr(table, sort, None) if sort in table.model_fields else None
        col = col if col is not None else getattr(table, default_sort)
        stmt = stmt.order_by(col.desc() if order == "desc" else col.asc()).offset((page - 1) * size).limit(size)
        return {"items": [to_out(o) for o in s.exec(stmt).all()], "total": total, "page": page, "size": size}

    @router.get("/{item_id}")
    def get_item(item_id: int, s: Session = Depends(session_dep), _: Principal = Depends(can_read)):
        o = s.get(table, item_id)
        if not o:
            raise HTTPException(404, f"{tag} not found")
        return to_out(o)

    @router.post("", status_code=201)
    def create(body: base, s: Session = Depends(session_dep), u: Principal = Depends(can_write)):
        data = prepare(body.model_dump(), None, s) if prepare else body.model_dump()
        o = table(**data)
        s.add(o)
        try:
            s.commit()
        except IntegrityError as e:
            s.rollback()
            raise _conflict(e)
        s.refresh(o)
        audit(u, service, "create", tag, o.id, name(o))
        return to_out(o)

    @router.patch("/{item_id}")
    def update(item_id: int, body: Patch, s: Session = Depends(session_dep), u: Principal = Depends(can_write)):
        o = s.get(table, item_id)
        if not o:
            raise HTTPException(404, f"{tag} not found")
        data = body.model_dump(exclude_unset=True)
        try:
            merged = base.model_validate({**o.model_dump(), **data}).model_dump()  # re-validate the merged record
        except ValidationError as e:
            raise HTTPException(422, "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()))
        data = {k: merged[k] for k in data}
        data = prepare(data, o, s) if prepare else data
        for k, v in data.items():
            setattr(o, k, v)
        s.add(o)
        try:
            s.commit()
        except IntegrityError as e:
            s.rollback()
            raise _conflict(e)
        s.refresh(o)
        audit(u, service, "update", tag, o.id, name(o))
        return to_out(o)

    def _delete(o, s, u):
        if protect:
            msg = protect(o, s)
            if msg:
                raise HTTPException(409, msg)
        label_, oid = name(o), o.id
        s.delete(o)
        try:
            s.commit()
        except IntegrityError as e:
            s.rollback()
            raise _conflict(e)
        audit(u, service, "delete", tag, oid, label_)

    @router.delete("/{item_id}", status_code=204)
    def delete(item_id: int, s: Session = Depends(session_dep), u: Principal = Depends(can_write)):
        o = s.get(table, item_id)
        if not o:
            raise HTTPException(404, f"{tag} not found")
        _delete(o, s, u)

    @router.post("/bulk-delete")
    def bulk_delete(body: Bulk, s: Session = Depends(session_dep), u: Principal = Depends(can_write)):
        done, failed = [], []
        for i in body.ids:
            o = s.get(table, i)
            if not o:
                continue
            try:
                _delete(o, s, u)
                done.append(i)
            except HTTPException as e:
                failed.append({"id": i, "reason": e.detail})
        return {"deleted": done, "failed": failed}

    return router
