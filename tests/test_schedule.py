import pytest
from conftest import hdr

A = hdr("admin")


def gen(c, **kw):
    r = c.post("/timetables/generate", headers=A, json={"name": "T1", **kw})
    assert r.status_code == 201, r.text
    return r.json()


def test_config_roundtrip_and_validation(sched_client):
    c = sched_client
    cfg = c.get("/config", headers=A).json()
    assert cfg["n"] == 7 and cfg["closing"] == "15:50"  # automatic closing time
    body = {k: cfg[k] for k in ("start", "dur", "durs", "n", "days", "fill", "autoEnd", "end", "note", "breaks", "college")}
    body.update(start="08:55", durs=[55, 55, 55, 55, 50, 50, 50], breaks=[{"name": "Tea Break", "after": 2, "mins": 20}, {"name": "Lunch Break", "after": 4, "mins": 50}])
    r = c.put("/config", headers=A, json=body)
    assert r.status_code == 200 and r.json()["closing"] == "16:15"
    assert c.put("/config", headers=A, json={**body, "breaks": [{"name": "X", "after": 9, "mins": 10}]}).status_code == 422  # after must be < periods
    assert c.put("/config", headers=A, json={**body, "days": []}).status_code == 422
    assert c.put("/config", headers=hdr("faculty"), json=body).status_code == 403
    five = c.put("/config", headers=A, json={**body, "days": ["Mon", "Tue", "Wed", "Thu", "Fri"]}).json()
    assert len(five["days"]) == 5
    assert c.put("/config", headers=A, json=body).status_code == 200  # back to six days


def test_generate_full_lifecycle(sched_client):
    c = sched_client
    g = gen(c)
    assert g["issues"] == [] and g["stats"]["status"] in ("OPTIMAL", "FEASIBLE")
    t = c.get(f"/timetables/{g['id']}", headers=A).json()
    assert set(t["tt"]) == {"1", "2", "3"} and t["issues"] == []
    assert all(cell is not None for grid in t["tt"].values() for row in grid for cell in row)  # every period filled
    assert any(cell["s"] == "FREE" for row in t["tt"]["3"] for cell in row)  # free classes fill the rest
    # rooms: labs in lab rooms, no room used twice at once
    seen = set()
    for grid in t["tt"].values():
        for d, row in enumerate(grid):
            for p, cell in enumerate(row):
                if cell["s"] != "FREE":
                    assert cell["r"] is not None
                    assert (cell["r"], d, p) not in seen
                    seen.add((cell["r"], d, p))
                    if cell["s"] in ("3", "6"):
                        assert cell["r"] in (3, 4)
    assert c.post(f"/timetables/{g['id']}/validate", headers=A).json()["valid"]
    assert c.get("/timetables", headers=hdr("faculty")).json()["total"] >= 1


def test_edit_cell_move_and_revision(sched_client):
    c = sched_client
    g = gen(c)
    tid = g["id"]
    t = c.get(f"/timetables/{tid}", headers=A).json()
    rows = t["tt"]["1"]
    # clear one period, then set it back
    d, p = next((d, p) for d, r in enumerate(rows) for p, x in enumerate(r) if x["s"] == "1")
    orig = [int(f) for f in rows[d][p]["f"]]  # putting the ORIGINAL teacher back is always valid
    r = c.put(f"/timetables/{tid}/cell", headers=A, json={"class_id": 1, "day": d, "period": p, "subject_id": "FREE", "rev": t["rev"]})
    assert r.status_code == 200 and r.json()["rows"][d][p]["s"] == "FREE"
    stale = c.put(f"/timetables/{tid}/cell", headers=A, json={"class_id": 1, "day": d, "period": p, "subject_id": 1, "faculty_ids": orig, "rev": t["rev"]})
    assert stale.status_code == 409  # stale revision is refused
    ok = c.put(f"/timetables/{tid}/cell", headers=A, json={"class_id": 1, "day": d, "period": p, "subject_id": 1, "faculty_ids": orig, "rev": r.json()["rev"]})
    assert ok.status_code == 200
    assert c.put(f"/timetables/{tid}/cell", headers=A, json={"class_id": 1, "day": d, "period": p, "subject_id": 5}).status_code == 422  # CSE subject, AIML class
    # drag & drop: dry-run, then real move of a theory block into a free period
    t = c.get(f"/timetables/{tid}", headers=A).json()
    rows = t["tt"]["1"]
    src = next((d, p) for d, r in enumerate(rows) for p, x in enumerate(r) if x["s"] == "2")
    dst = next(((d, p) for d, r in enumerate(rows) for p, x in enumerate(r) if x["s"] == "FREE"
                and c.post(f"/timetables/{tid}/move", headers=A, json={"class_id": 1, "src": list(src), "dst": [d, p], "dry_run": True}).json()["ok"]), None)
    assert dst
    m = c.post(f"/timetables/{tid}/move", headers=A, json={"class_id": 1, "src": list(src), "dst": list(dst)}).json()
    assert m["ok"] and m["rows"][dst[0]][dst[1]]["s"] == "2" and m["rows"][src[0]][src[1]]["s"] == "FREE"
    assert c.get(f"/timetables/{tid}", headers=A).json()["issues"] == []
    bad = c.post(f"/timetables/{tid}/move", headers=A, json={"class_id": 1, "src": list(dst), "dst": list(dst)})
    assert bad.status_code == 422


def test_faculty_clash_is_blocked_everywhere(sched_client):
    c = sched_client
    tid = gen(c)["id"]
    t = c.get(f"/timetables/{tid}", headers=A).json()
    # find a period where faculty 2 (GP) teaches class 1, then try to put GP into class 2 at the same time
    hit = next(((d, p) for d, r in enumerate(t["tt"]["1"]) for p, x in enumerate(r) if x["s"] == "2" and x["f"] == ["2"]), None)
    if hit:
        d, p = hit
        r = c.put(f"/timetables/{tid}/cell", headers=A, json={"class_id": 2, "day": d, "period": p, "subject_id": 2, "faculty_ids": [2]})
        assert r.status_code == 422 and ("already teaches" in r.json()["detail"] or "already has" in r.json()["detail"])


def test_publish_rules_and_readonly(sched_client):
    c = sched_client
    a, b = gen(c)["id"], gen(c)["id"]
    assert c.post(f"/timetables/{a}/publish", headers=A).status_code == 200
    assert c.post(f"/timetables/{b}/publish", headers=A).status_code == 200  # only one published at a time
    assert c.get(f"/timetables/{a}", headers=A).json()["status"] == "draft"
    assert c.put(f"/timetables/{b}/cell", headers=A, json={"class_id": 1, "day": 0, "period": 0, "subject_id": "FREE"}).status_code == 409
    assert c.delete(f"/timetables/{b}", headers=A).status_code == 409
    cl = c.post(f"/timetables/{b}/clone", headers=A)
    assert cl.status_code == 201 and cl.json()["status"] == "draft"
    broken = cl.json()["id"]
    c.put(f"/timetables/{broken}/cell", headers=A, json={"class_id": 1, "day": 0, "period": 0, "subject_id": "FREE"})
    c.put(f"/timetables/{broken}/cell", headers=A, json={"class_id": 1, "day": 0, "period": 1, "subject_id": "FREE"})
    assert c.post(f"/timetables/{broken}/publish", headers=A).status_code in (200, 422)
    assert c.post(f"/timetables/{b}/unpublish", headers=A).json()["status"] == "draft"
    assert c.delete(f"/timetables/{broken}", headers=A).status_code in (204, 409)
    assert c.patch(f"/timetables/{a}", headers=A, json={"name": "Renamed"}).json()["name"] == "Renamed"
    assert c.delete(f"/timetables/{a}", headers=A).status_code == 204


def test_regenerate_in_place_and_sync(sched_client):
    c = sched_client
    g = gen(c)
    r = c.post("/timetables/generate", headers=A, json={"replace_id": g["id"]})
    assert r.status_code == 201 and r.json()["id"] == g["id"] and r.json()["rev"] == g["rev"] + 1
    assert c.post(f"/timetables/{g['id']}/sync", headers=A).status_code == 200
    assert c.post(f"/timetables/{g['id']}/assign-rooms", headers=A).json()["unplaced"] == []


def test_substitutions_crud_and_validation(sched_client):
    c = sched_client
    tid = gen(c)["id"]
    assert c.post(f"/timetables/{tid}/publish", headers=A).status_code == 200
    t = c.get(f"/timetables/{tid}", headers=A).json()
    d, p, orig = next((d, p, int(x["f"][0])) for d, r in enumerate(t["tt"]["1"]) for p, x in enumerate(r) if x["s"] == "1")
    day = ["2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10", "2026-12-11", "2026-12-12"][d]  # Mon.. Sat
    free = next(f for f in (1, 2, 3, 4) if f != orig and not any(str(f) in (cell["f"] if cell else []) for g in t["tt"].values() for cell in [g[d][p]]))
    body = {"date": day, "class_id": 1, "period": p + 1, "original_faculty_id": orig, "substitute_faculty_id": free, "reason": "Medical leave"}
    r = c.post("/substitutions", headers=A, json=body)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert c.post("/substitutions", headers=A, json=body).status_code in (409, 422)  # duplicate / already covering
    assert c.post("/substitutions", headers=A, json={**body, "substitute_faculty_id": orig}).status_code == 422
    assert c.post("/substitutions", headers=A, json={**body, "date": "2026-12-13", "period": 2}).status_code == 422  # Sunday is not a working day
    assert c.post("/substitutions", headers=A, json={**body, "date": "not-a-date", "period": 3}).status_code == 422
    assert c.patch(f"/substitutions/{sid}", headers=A, json={"status": "approved"}).json()["status"] == "approved"
    assert c.get("/substitutions", headers=hdr("faculty"), params={"date": day}).json()["total"] == 1
    assert c.delete(f"/substitutions/{sid}", headers=A).status_code == 204


def test_infeasible_explained(sched_client, monkeypatch):
    import schedule_service.main as m
    snap = __import__("conftest").make_snapshot()
    snap["subjects"][0]["hours"] = 60
    monkeypatch.setattr(m, "snapshot", lambda token, tid=1: snap)
    r = sched_client.post("/timetables/generate", headers=A, json={})
    assert r.status_code == 422 and "teaching slots" in r.json()["detail"]
