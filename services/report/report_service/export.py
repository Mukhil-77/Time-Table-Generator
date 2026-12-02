"""PDF (ReportLab, KPRIET-style class timetable) and Excel (openpyxl) exports."""
import io
from datetime import date
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from tt_common.layout import FREE, applies, days_of, gap_after, hhmm, layout

ROM = {1: "I", 2: "II", 3: "III", 4: "IV"}
FULLMAP = {"Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday", "Fri": "Friday", "Sat": "Saturday", "Sun": "Sunday"}


def sec_label(s):
    return s.get("label") or f"{s['dept']} {ROM.get(s['year'], s['year'])}" + (f"-{s['sec']}" if s.get("sec") else "")


def _blocks(row, gp):
    """row: per-period keys (None | (code, line2, is_lab, ident)). Yields (period, span, key); labs pair up."""
    p = 0
    while p < len(row):
        k = row[p]
        if k is None:
            p += 1
            continue
        span = 2 if k[2] and p + 1 < len(row) and row[p + 1] == k and not gp.get(p) else 1
        yield p, span, k
        p += span


def views(kind, cfg, col, secs, tt, subjects, faculty, ids=None):
    n, nd = cfg["n"], len(days_of(cfg))
    typ = {s["c"]: s["t"] for s in subjects}
    if kind == "faculty":
        for fid, name, dept in [(f[0], f[1], f[2] if len(f) > 2 else "") for f in faculty]:
            if ids and fid not in ids:
                continue
            rows = []
            for d in range(nd):
                row = [None] * n
                for sec in secs:
                    g = tt.get(sec["id"])
                    for p in range(n):
                        c = g[d][p] if g else None
                        if c and fid in c["f"]:
                            row[p] = (c["s"], f"({sec_label(sec)})", typ.get(c["s"]) == "L", sec["id"])
                rows.append(row)
            total = sum(1 for r in rows for k in r if k)
            info = [["Faculty Name", name, "Academic Year", col.get("ay", "")],
                    ["Department", dept or "-", "w.e.f", col.get("wef", "")],
                    ["Faculty ID", fid, "Periods / week", str(total)]]
            yield {"kind": "faculty", "title": name, "rows": rows, "info": info}
    else:
        for sec in secs:
            if ids and sec["id"] not in ids:
                continue
            g = tt.get(sec["id"]) or [[None] * n for _ in range(nd)]
            rows = [[((c["s"], "(" + "/".join(c["f"]) + ")", typ.get(c["s"]) == "L", sec["id"]) if c["s"] != FREE
                      else ("Free Class", "", False, sec["id"])) if c else None for c in g[d]] for d in range(nd)]
            assigned = {}
            for d in range(nd):
                for c in g[d]:
                    if c:
                        for f in c["f"]:
                            assigned.setdefault(c["s"], [])
                            if f not in assigned[c["s"]]:
                                assigned[c["s"]].append(f)
            yield {"kind": "class", "sec": sec, "title": sec_label(sec), "rows": rows, "assigned": assigned}


class Vert(Flowable):
    """Vertical (bottom-to-top) label that fills a merged break column."""
    def __init__(self, text, w, h, size=7.5):
        super().__init__()
        self.text, self.w, self.h, self.size = text, w, h, size

    def wrap(self, aw, ah):
        return self.w, self.h

    def draw(self):
        c = self.canv
        c.saveState()
        c.setFont("Helvetica-Bold", self.size)
        c.translate(self.w / 2 + self.size / 3, self.h / 2)
        c.rotate(90)
        c.drawCentredString(0, 0, self.text)
        c.restoreState()


def to_pdf(cfg, col, secs, tt, subjects, faculty, kind="class", ids=None):
    items = layout(cfg)[0]
    gp = gap_after(items)
    W = A4[0] - 56
    fn = {f[0]: f[1] for f in faculty}
    st_c = ParagraphStyle("c", fontName="Helvetica", fontSize=7.5, leading=9, alignment=1)
    st_t = ParagraphStyle("t", fontName="Helvetica", fontSize=7.5, leading=9)
    st_h = ParagraphStyle("h", fontName="Helvetica-Bold", fontSize=12, leading=15)
    st_ti = ParagraphStyle("ti", fontName="Helvetica-Bold", fontSize=10, alignment=1, spaceBefore=6, spaceAfter=6)
    st_n = ParagraphStyle("n", fontName="Helvetica-Bold", fontSize=8, spaceBefore=3, spaceAfter=6)
    BLK, GREY = colors.HexColor("#222222"), colors.HexColor("#ececf3")
    np_ = sum(1 for x in items if x["k"] == "p")
    nb = len(items) - np_
    c0, bw = 54, 19
    pw = (W - c0 - bw * nb) / max(np_, 1)
    widths = [c0] + [bw if x["k"] == "b" else pw for x in items]
    pcol = {x["i"]: j + 1 for j, x in enumerate(items) if x["k"] == "p"}
    nd = len(days_of(cfg))
    names = [FULLMAP.get(x, x) for x in days_of(cfg)]
    heights = [14, 14, 14, 14] + [34] * nd
    vh = sum(heights[1:])

    def timetable(v):
        nc = len(widths)
        rows = [["Timing /\nDay", "Period"] + [""] * (nc - 2),
                [""] + ["" if x["k"] == "b" else str(x["i"] + 1) for x in items],
                ["Start Time"] + ["" if x["k"] == "b" else hhmm(x["s"]) for x in items],
                ["End Time"] + ["" if x["k"] == "b" else hhmm(x["e"]) for x in items]]
        ts = [("GRID", (0, 0), (-1, -1), 0.7, BLK), ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
              ("FONTSIZE", (0, 0), (-1, -1), 8), ("ALIGN", (0, 0), (-1, -1), "CENTER"),
              ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("BACKGROUND", (0, 0), (-1, 3), GREY),
              ("BACKGROUND", (0, 4), (0, -1), GREY), ("FONTNAME", (0, 0), (-1, 3), "Helvetica-Bold"),
              ("FONTNAME", (0, 4), (0, -1), "Helvetica-Bold"), ("SPAN", (0, 0), (0, 1)), ("SPAN", (1, 0), (-1, 0)),
              ("LEFTPADDING", (0, 0), (-1, -1), 2), ("RIGHTPADDING", (0, 0), (-1, -1), 2),
              ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1)]
        for d in range(nd):
            row = [names[d]] + [""] * (nc - 1)
            for p, span, k in _blocks(v["rows"][d], gp):
                para = Paragraph(escape(k[0]) + (f"<br/>{escape(k[1])}" if k[1] else ""), st_c)
                row[pcol[p]] = para
                if span == 2:
                    if pcol[p + 1] == pcol[p] + 1:
                        ts.append(("SPAN", (pcol[p], 4 + d), (pcol[p + 1], 4 + d)))
                    else:
                        row[pcol[p + 1]] = Paragraph(escape(k[0]) + (f"<br/>{escape(k[1])}" if k[1] else ""), st_c)
            rows.append(row)
        for j, x in enumerate(items, start=1):
            if x["k"] == "b":
                rows[1][j] = Vert(f"{x['n']} ({x['e'] - x['s']} Minutes)", bw - 4, vh)
                ts += [("SPAN", (j, 1), (j, 3 + nd)), ("BACKGROUND", (j, 1), (j, 3 + nd), GREY)]
        t = Table(rows, colWidths=widths, rowHeights=heights)
        t.setStyle(TableStyle(ts))
        return t

    def info_table(v):
        if v["kind"] == "class":
            s = v["sec"]
            ys = s.get("ys") or ROM.get(s["year"], str(s["year"]))
            rows = [["Department", ":", s["dept"], "Academic Year", ":", col.get("ay", "")],
                    ["Year/Semester", ":", ys, "Section", ":", s.get("sec") or "-"],
                    ["Lecturer Hall", ":", s.get("hall", ""), "w.e.f", ":", col.get("wef", "")],
                    ["Chief Mentor", ":", s.get("mentor", ""), "", "", ""]]
            span = [("SPAN", (2, 3), (5, 3))]
        else:
            rows = [[a, ":", b, c, ":", d] for a, b, c, d in v["info"]]
            span = []
        t = Table(rows, colWidths=[78, 10, W * 0.34, 82, 10, W - 78 - 10 - W * 0.34 - 82 - 10], rowHeights=15)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.7, BLK), ("FONTSIZE", (0, 0), (-1, -1), 8),
                               ("FONTNAME", (0, 0), (-1, -1), "Helvetica"), ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                               ("FONTNAME", (3, 0), (3, -1), "Helvetica-Bold"), ("BACKGROUND", (0, 0), (0, -1), GREY),
                               ("BACKGROUND", (3, 0), (3, 2 if v["kind"] == "class" else -1), GREY), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")] + span))
        return t

    def course_table(v):
        sec = v["sec"]
        subs = [sb for sb in subjects if applies(sb, sec)]
        rows = [["S.No", "Type*", "Code", "Course Title", "Faculty Name", "Abbrv.", "Credit", "Hours"]]
        merges, prev, start = [], None, 1
        for i, sb in enumerate(subs, start=1):
            fac = v["assigned"].get(sb["c"]) or (sb["f"] if sb.get("joint") else [])
            cat = sb.get("cat") or sb["t"]
            rows.append([str(i), cat if cat != prev else "", sb["c"], Paragraph(escape(sb["n"]), st_t),
                         Paragraph("<br/>".join(escape(fn.get(f, f)) for f in fac) or "-", st_t),
                         Paragraph("<br/>".join(escape(f) for f in fac) or "-", st_c),
                         str(sb.get("cr", "")), str(sb["w"])])
            if cat != prev:
                if prev is not None and i - 1 > start:
                    merges.append((start, i - 1))
                start, prev = i, cat
        if prev is not None and len(subs) > start:
            merges.append((start, len(subs)))
        wd = [26, 38, 66, 150, 125, 36, 36, 32]
        k = W / sum(wd)
        t = Table(rows, colWidths=[w * k for w in wd], repeatRows=1)
        t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.7, BLK), ("FONTSIZE", (0, 0), (-1, -1), 8),
                               ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("BACKGROUND", (0, 0), (-1, 0), GREY),
                               ("ALIGN", (0, 0), (2, -1), "CENTER"), ("ALIGN", (5, 0), (-1, -1), "CENTER"),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE")] + [("SPAN", (1, a), (1, b)) for a, b in merges]))
        return t

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 7.5)
        canvas.drawString(28, 16, f"{col.get('name', '')}  |  Generated {date.today():%d %b %Y}")
        canvas.drawRightString(A4[0] - 28, 16, f"Page {doc.page}")

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=28, rightMargin=28, topMargin=26, bottomMargin=30)
    story = []
    for i, v in enumerate(views(kind, cfg, col, secs, tt, subjects, faculty, ids)):
        if i:
            story.append(PageBreak())
        story += [Paragraph(escape(col.get("name", "")) + f"<br/><font size=9 name=Helvetica>{escape(col.get('addr', ''))}</font>", st_h),
                  Spacer(1, 4), Paragraph("<u>" + ("CLASS TIMETABLE" if v["kind"] == "class" else "FACULTY TIMETABLE") + "</u>", st_ti),
                  info_table(v), Spacer(1, 8), timetable(v)]
        if cfg.get("note"):
            story.append(Paragraph(escape(cfg["note"]), st_n))
        story.append(Spacer(1, 8))
        if v["kind"] == "class":
            story.append(course_table(v))
    if not story:
        story = [Paragraph("Nothing to export.", st_t)]
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


def to_xlsx(cfg, col, secs, tt, subjects, faculty, kind="class", ids=None):
    items = layout(cfg)[0]
    gp = gap_after(items)
    nd = len(days_of(cfg))
    names = [FULLMAP.get(x, x) for x in days_of(cfg)]
    wb, used, first = Workbook(), set(), True
    for v in views(kind, cfg, col, secs, tt, subjects, faculty, ids):
        name = "".join(ch for ch in v["title"] if ch not in '[]:*?/\\')[:28] or "Sheet"
        base, k = name, 2
        while name in used:
            name, k = f"{base[:25]}_{k}", k + 1
        used.add(name)
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = name
        ws.append([col.get("name", "")])
        ws.append([("Class Timetable - " if v["kind"] == "class" else "Faculty Timetable - ") + v["title"] + f"   |   {col.get('ay', '')}   |   generated {date.today():%d %b %Y}"])
        ws["A1"].font, ws["A2"].font = Font(bold=True, size=14), Font(italic=True)
        ws.append(["Day"] + [(f"P{x['i'] + 1}\n" if x["k"] == "p" else f"{x['n']}\n") + f"{hhmm(x['s'])}-{hhmm(x['e'])}" for x in items])
        pcol = {x["i"]: j + 2 for j, x in enumerate(items) if x["k"] == "p"}
        for d in range(nd):
            ws.append([names[d]] + [x["n"] if x["k"] == "b" else "" for x in items])
            for p, span, k in _blocks(v["rows"][d], gp):
                ws.cell(4 + d, pcol[p]).value = f"{k[0]}\n{k[1]}".strip()
                if span == 2 and pcol[p + 1] == pcol[p] + 1:
                    ws.merge_cells(start_row=4 + d, start_column=pcol[p], end_row=4 + d, end_column=pcol[p + 1])
        for row in ws.iter_rows(min_row=3, max_row=3 + nd):
            for c in row:
                c.alignment = Alignment(wrap_text=True, horizontal="center", vertical="center")
        for c in ws[3]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="4F46E5")
        for j, x in enumerate(items, start=2):
            ws.column_dimensions[ws.cell(3, j).column_letter].width = 14
            if x["k"] == "b":
                for r in range(4, 4 + nd):
                    ws.cell(r, j).fill = PatternFill("solid", fgColor="FFF2D4")
        ws.column_dimensions["A"].width = 11
        for r in range(3, 4 + nd):
            ws.row_dimensions[r].height = 34
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
