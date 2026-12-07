"""Pure timetable layout helpers (no solver dependency): periods, automatic breaks, closing time, working days."""

DAYS = 6  # default number of working days (Mon-Sat); cfg["days"] overrides it


DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


FREE = "FREE"  # a "Free Class": a filled period with no subject and no faculty


def days_of(cfg):
    return list(cfg.get("days") or DAY_NAMES[:DAYS])


def mins(t):
    h, m = t.split(":")
    return int(h) * 60 + int(m)


def hhmm(x):
    return f"{x // 60:02d}:{x % 60:02d}"


def layout(cfg):
    """Return (items, warnings): periods {k:'p',i,s,e} and breaks {k:'b',n,s,e} in time order.
    Breaks are placed automatically: {name, after:N, mins} sits after period N and everything is timed from the
    start. cfg['durs'] gives each period its own length; otherwise cfg['dur'] is used."""
    t, out, p, used, warn = mins(cfg["start"]), [], 0, set(), []
    br = cfg["breaks"]
    durs = cfg.get("durs") or []
    dur = lambda i: int(durs[i]) if i < len(durs) and durs[i] else int(cfg["dur"])
    if all("after" in b for b in br):
        for b in br:
            if not 1 <= int(b["after"]) < cfg["n"]:
                warn.append(f"{b['name']}: must come after a period between 1 and {cfg['n'] - 1}")
            if int(b.get("mins", 0)) <= 0:
                warn.append(f"{b['name']}: length must be above 0 minutes")
        for i in range(cfg["n"]):
            out.append({"k": "p", "i": i, "s": t, "e": t + dur(i)})
            t += dur(i)
            for b in br:
                if int(b["after"]) == i + 1 < cfg["n"] and int(b.get("mins", 0)) > 0:
                    out.append({"k": "b", "n": b["name"], "s": t, "e": t + int(b["mins"])})
                    t += int(b["mins"])
    else:  # legacy: breaks with explicit start/end times
        br = sorted(br, key=lambda b: mins(b["s"]))
        for b in br:
            if mins(b["e"]) <= mins(b["s"]):
                warn.append(f"{b['name']}: end must be after start")
        guard = 0
        while p < cfg["n"] and guard < 500:
            guard += 1
            d = dur(p)
            hit = next((i for i, b in enumerate(br) if i not in used and mins(b["e"]) > mins(b["s"])
                        and mins(b["s"]) < t + d and mins(b["e"]) > t), None)
            if hit is not None:
                b = br[hit]
                used.add(hit)
                if mins(b["s"]) > t:
                    warn.append(f"{b['name']} does not align with a period boundary ({mins(b['s']) - t} min unused)")
                out.append({"k": "b", "n": b["name"], "s": mins(b["s"]), "e": mins(b["e"])})
                t = mins(b["e"])
                continue
            out.append({"k": "p", "i": p, "s": t, "e": t + d})
            p += 1
            t += d
    if not cfg.get("autoEnd", True) and cfg.get("end") and t > mins(cfg["end"]):
        warn.append(f"Day ends at {hhmm(t)}, after closing time {cfg['end']}")
    return out, warn


def closing(cfg):
    items = layout(cfg)[0]
    return hhmm(items[-1]["e"]) if items else cfg["start"]


def gap_after(items):
    """gap[i] is True when a break sits between period i and i+1 (labs may not span it)."""
    gap, last = {}, -1
    for x in items:
        if x["k"] == "p":
            last = x["i"]
        elif last >= 0:
            gap[last] = True
    return gap


def applies(sb, sec):
    return sb.get("dept") in (None, sec.get("dept")) and sb.get("year") in (None, sec.get("year"))
