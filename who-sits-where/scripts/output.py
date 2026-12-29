# © 2026 米球® Mitchell Chen（陳彥輔）版權所有，以 MIT 授權釋出
"""把排好的結果做成可以改、可以印的檔案。需要 python-pptx、openpyxl；轉 PDF 需要 LibreOffice。"""
import os
import re
import shutil
import subprocess
import tempfile
from collections import Counter

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Mm, Pt

from engine import ROLE_ZH

KAI = "標楷體"
INK, LINE, SOFT, MAIN = "000000", "555555", "F2F2F2", "FFF2CC"


def width(s):
    """文字寬度，以一個中文字為 1。"""
    return sum(1 if ord(c) > 0x2E7F else .33 if c in " .,'il-" else .62 for c in str(s)) or .1


def fit(s, w_mm, h_mm, most):
    """放得進這個寬高的字級（點）。"""
    return max(3, min(most, w_mm / width(s) / .3528 * .96, h_mm / .3528 / 1.3))


def rgb(x):
    return RGBColor.from_string(x)


def new_deck(w, h):
    d = Presentation()
    d.slide_width, d.slide_height = Mm(w), Mm(h)
    c = d.core_properties
    c.author = c.last_modified_by = c.title = c.comments = c.keywords = ""
    return d


def page(d):
    return d.slides.add_slide(d.slide_layouts[6])


def text(slide, x, y, w, h, lines, font, turn=0, shape=None, fill=None, line=None, anchor=MSO_ANCHOR.MIDDLE, align=PP_ALIGN.CENTER):
    """lines 是 [(文字, 字級, 粗體)]。座標單位是公釐，左上角起算。"""
    if shape is None:
        s = slide.shapes.add_textbox(Mm(x), Mm(y), Mm(w), Mm(h))
    else:
        s = slide.shapes.add_shape(shape, Mm(x), Mm(y), Mm(w), Mm(h))
        s.shadow.inherit = False
        if fill:
            s.fill.solid()
            s.fill.fore_color.rgb = rgb(fill)
        else:
            s.fill.background()
        if line:
            s.line.color.rgb = rgb(line)
            s.line.width = Pt(.75)
        else:
            s.line.fill.background()
    s.rotation = turn
    f = s.text_frame
    f.word_wrap = False
    f.margin_left = f.margin_right = f.margin_top = f.margin_bottom = 0
    f.vertical_anchor = anchor
    for i, (t, size, bold) in enumerate(lines):
        p = f.paragraphs[0] if i == 0 else f.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = str(t)
        r.font.size, r.font.bold, r.font.name = Pt(round(size, 1)), bold, font
        r.font.color.rgb = rgb(INK)
        ea = r._r.get_or_add_rPr().makeelement(qn("a:ea"), {"typeface": font})
        r._r.get_or_add_rPr().append(ea)
    return s


def dash(slide, x1, y1, x2, y2):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Mm(x1), Mm(y1), Mm(x2), Mm(y2))
    c.line.color.rgb, c.line.width = rgb("BBBBBB"), Pt(.5)
    c.line.dash_style = 4


# ── 座位圖 ──

def second(a, field):
    return {"org": a.get("org"), "title": a.get("title"), "group": a.get("group")}.get(field) or ""


def draw(slide, res, tables, box, field, font, names=True, sides=True):
    """把幾張桌子畫進 box（公釐）。回傳姓名的字級。"""
    x0, y0, w, h = box
    pts = [p for t in tables for p in t["draw_seats"]]
    ex = [(p[0] - .55, p[1] - .35, p[0] + .55, p[1] + .35) for p in pts]
    ex += [(s[1] - s[3] / 2, s[2] - s[4] / 2, s[1] + s[3] / 2, s[2] + s[4] / 2) for t in tables for s in t["draw_shapes"]]
    a, b, c, d = min(e[0] for e in ex), min(e[1] for e in ex), max(e[2] for e in ex), max(e[3] for e in ex)
    pad = 9 if sides else 0
    k = min((w - 2 * pad) / (c - a), (h - 2 * pad) / (d - b), 30)
    ox, oy = x0 + (w - k * (c - a)) / 2 - k * a, y0 + (h - k * (d - b)) / 2 - k * b
    people = {(r["table"], r["seat"]): r for r in res["assignments"]}
    size = min([fit(r["name"], k * .96, k * .27, 20) for r in res["assignments"]] + [20])
    for t in tables:
        big = None
        for kind, sx, sy, sw, sh in t["draw_shapes"]:
            sp = text(slide, ox + k * (sx - sw / 2), oy + k * (sy - sh / 2), k * sw, k * sh, [], font,
                      shape=MSO_SHAPE.OVAL if kind == "ellipse" else MSO_SHAPE.RECTANGLE, fill=MAIN if t["main"] else SOFT, line=LINE)
            if big is None or sw * sh > big[1]:
                big = (sp, sw * sh, sx, sy, sw, sh)
        count = sum(1 for r in res["assignments"] if r["table"] == t["id"])
        if big and (len(res["tables"]) > 1 or t["main"]):
            _, _, sx, sy, sw, sh = big
            ls = [(t["id"], fit(t["id"], k * sw * .8, k * sh * (.4 if names else .5), 30), True)]
            if t["type"] == "round":
                ls.append((f"{count} 人", ls[0][1] * .6, False))
            text(slide, ox + k * (sx - sw / 2), oy + k * (sy - sh / 2), k * sw, k * sh, ls, font)
        for i, (px, py) in enumerate(t["draw_seats"]):
            r = people.get((t["id"], i + 1))
            bx, by, bw, bh = ox + k * (px - .5), oy + k * (py - .26), k, k * .52
            if not names:
                text(slide, bx + bw * .3, by + bh * .1, bw * .4, bw * .4, [], font, shape=MSO_SHAPE.OVAL, fill="808080" if r else "FFFFFF", line=LINE)
                continue
            if not r:
                text(slide, bx, by, bw, bh, [], font, shape=MSO_SHAPE.ROUNDED_RECTANGLE, line="CCCCCC")
                continue
            ls = [(r["name"], min(size * 1.15, fit(r["name"], bw * .96, bh * .52, 20)), True)]
            sub = second(r, field)
            if sub:
                ls.append((sub, fit(sub, bw * .96, bh * .36, size * .75), False))
            text(slide, bx, by, bw, bh, ls, font, shape=MSO_SHAPE.ROUNDED_RECTANGLE, fill="FFFFFF", line=LINE)
    if sides:
        lab = {}
        for key, name in (("stage", "舞台"), ("door", "門")):
            if res.get(key):
                lab.setdefault(res[key], []).append(name)
        for side, v in lab.items():
            s = "、".join(v)
            lw = 60 if "舞台" in s else 24
            X, Y, W, H, tn = {"top": (x0 + w / 2 - lw / 2, y0, lw, 7, 0), "bottom": (x0 + w / 2 - lw / 2, y0 + h - 7, lw, 7, 0),
                              "left": (x0 - lw / 2 + 3.5, y0 + h / 2 - 3.5, lw, 7, 270), "right": (x0 + w - lw / 2 - 3.5, y0 + h / 2 - 3.5, lw, 7, 90)}[side]
            if s == "門" and tn:
                X, Y, W, H, tn = (x0 if side == "left" else x0 + w - 7), y0 + h / 2 - 12, 7, 24, 0
            text(slide, X, Y, W, H, [(s, 12, True)], font, turn=tn, shape=MSO_SHAPE.RECTANGLE, fill="DDDDDD", line=LINE)
    return size


def chart(res, path, font, paper="A4", field="org"):
    W, H = {"A4": (297, 210), "A3": (420, 297)}[paper]
    M = 10

    def head(s, extra=""):
        t = res["title"] + extra
        text(s, M, 6, W - 2 * M, 11, [(t, fit(t, W - 2 * M, 11, 24), True)], font)
        sub = "　".join(x for x in (res["date"], res["venue"]) if x)
        if sub:
            text(s, M, 17, W - 2 * M, 6, [(sub, fit(sub, W - 2 * M, 6, 12), False)], font)
    d = new_deck(W, H)
    s = page(d)
    head(s)
    box = (M, 25, W - 2 * M, H - 33)
    tables = res["tables"]
    size = draw(s, res, tables, box, field, font)
    if size < 6.5 and len(tables) > 1:
        # 整張圖印不下看得清楚的姓名：第一頁只留桌位，後面每頁幾桌列出姓名。
        d = new_deck(W, H)
        s = page(d)
        head(s)
        draw(s, res, tables, box, field, font, names=False)
        cols, rows_ = (3, 2)
        for i in range(0, len(tables), cols * rows_):
            s = page(d)
            head(s, "　各桌名單")
            for j, t in enumerate(tables[i:i + cols * rows_]):
                cw, ch = (W - 2 * M) / cols, (H - 33) / rows_
                draw(s, res, [t], (M + cw * (j % cols) + 2, 25 + ch * (j // cols) + 2, cw - 4, ch - 4), field, font, sides=False)
    n = len(d.slides)
    for i, s in enumerate(d.slides):
        text(s, W - M - 50, H - 8, 50, 5, [(f"第 {i + 1} 頁，共 {n} 頁", 9, False)], font, align=PP_ALIGN.RIGHT)
    d.save(path)
    return size


# ── 桌牌與立牌 ──

def spaced(name):
    """兩個字的中文姓名中間空一格，和三個字的看起來一樣寬。"""
    return f"{name[0]}　{name[1]}" if len(name) == 2 and all("\u4e00" <= c <= "\u9fff" for c in name) else name


def face(slide, x, y, w, h, top, name, bottom, font, turn=0, logo=None):
    """一面牌子：上面單位、中間姓名、下面職稱。"""
    pad = max(3, w * .05)
    iw = w - 2 * pad
    parts = [(top, .22), (name, .5 if bottom or top else .7), (bottom, .22)]
    parts = [(t, r) for t, r in parts if t]
    total = sum(r for _, r in parts)
    cy = h * (1 - total * .92) / 2
    for t, r in parts:
        ph = h * r * .92
        size = fit(t, iw, ph, 200)
        yy = y + (h - cy - ph if turn else cy)
        text(slide, x + pad, yy, iw, ph, [(t, size, t == name)], font, turn=turn)
        cy += ph
    if logo:
        lh = h * .16
        p = slide.shapes.add_picture(logo, Mm(x + 4), Mm(y + 4), height=Mm(lh))
        if turn:
            p.left, p.top, p.rotation = Mm(x + w - 4) - p.width, Mm(y + h - 4) - p.height, 180


def cards(items, path, font, style="stand", size=None, logo=None, both=True):
    """items 是 [(上行, 姓名, 下行)]。style：stand 壓克力立牌插卡、tent 對折三角桌牌、small 小桌卡。"""
    if style == "tent":
        d = new_deck(210, 297)
        w, h = size or (210, 100)
        if h > 125 or w > 210:
            raise ValueError("三角桌牌每面最高 125 公釐、寬 210 公釐。")
        base = (297 - 2 * h) / 2
        for a, n, b in items:
            s = page(d)
            face(s, (210 - w) / 2, base, w, h, a, n, b, font, 180, logo)
            face(s, (210 - w) / 2, base + h, w, h, a, n, b, font, 0, logo)
            for y in (base, base + h, base + 2 * h):
                dash(s, 0, y, 210, y)
        d.save(path)
        return len(d.slides)
    w, h = size or ((200, 100) if style == "stand" else (90, 55))
    fold = style == "small" and both
    H = h * 2 if fold else h
    if style == "stand" and both:
        items = [x for x in items for _ in range(2)]
    PW, PH = (210, 297)
    if w > PW - 6 or (PW // w) * (PH // H) < (PH // w) * (PW // H):
        PW, PH = 297, 210
    cols, rows = int((PW - 6) // w), int((PH - 6) // H)
    if cols < 1 or rows < 1:
        raise ValueError(f"{w}x{h} 公釐放不進 A4。")
    mx, my = (PW - cols * w) / 2, (PH - rows * H) / 2
    d = new_deck(PW, PH)
    per = cols * rows
    for i in range(0, len(items), per):
        s = page(d)
        for c in range(cols + 1):
            dash(s, mx + c * w, my, mx + c * w, my + rows * H)
        for r in range(rows + 1):
            dash(s, mx, my + r * H, mx + cols * w, my + r * H)
        for j, (a, n, b) in enumerate(items[i:i + per]):
            x, y = mx + (j % cols) * w, my + (j // cols) * H
            if fold:
                face(s, x, y, w, h, a, n, b, font, 180, logo)
                face(s, x, y + h, w, h, a, n, b, font, 0, logo)
                for q in (0, w - 6):
                    dash(s, x + q, y + h, x + q + 6, y + h)
            else:
                face(s, x, y, w, h, a, n, b, font, 0, logo)
    d.save(path)
    return len(d.slides)


def card_item(a, show):
    top = a.get("org", "") if "org" in show else ""
    return top, a.get("card") or spaced(a["name"]), a.get("title", "") if "title" in show else ""


# ── 名單 ──

def stroke_key(name):
    """常用字的 Big5 編碼是照筆畫排的，拿來當筆畫排序；罕用字排在後面。"""
    out = []
    for c in name:
        try:
            b = c.encode("big5")
            out.append((0 if b[0] < 0xC9 else 1, b))
        except UnicodeEncodeError:
            out.append((2, c.encode("utf-8")))
    return out


def sheet(wb, name, head, rows, title, note=""):
    ws = wb.create_sheet(name)
    n = len(head)
    ws.append([title])
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=n)
    ws.append([note])
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=n)
    ws.append(head)
    for r in rows:  # 以等號等開頭的內容當成文字，避免被當成公式執行。
        ws.append(list(r))
        for c in ws[ws.max_row]:
            if isinstance(c.value, str):
                c.data_type = "s"
    thin = Side(style="thin", color="999999")
    for i, row in enumerate(ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=n), 1):
        for c in row:
            c.font = Font(name=KAI, size=16 if i == 1 else 12, bold=i in (1, 3))
            c.alignment = Alignment(horizontal="center" if i <= 3 else "left", vertical="center", wrap_text=True)
            if i >= 3:
                c.border = Border(thin, thin, thin, thin)
            if i == 3:
                c.fill = PatternFill("solid", fgColor="E7E6E6")
    for j in range(n):
        m = max([width(head[j])] + [width(r[j]) for r in rows if r[j] not in (None, "")])
        ws.column_dimensions[get_column_letter(j + 1)].width = min(60, max(8, m * 2.3 + 3))
    ws.freeze_panes = "A4"
    ws.print_title_rows = "3:3"
    ws.page_setup.paperSize, ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 9, 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.oddFooter.center.text = "第 &P 頁，共 &N 頁"
    return ws


def book():
    wb = Workbook()
    wb.remove(wb.active)
    wb.properties.creator = ""
    return wb


def work_list(res, path):
    """工作用名單，含餐點與備註，不要張貼。"""
    wb = book()
    A = res["assignments"]
    exact = {t["id"]: t["exact"] for t in res["tables"]}
    diet = lambda a: "、".join(x for x in (a.get("meal"), "兒童椅" if a.get("child") else "", "無障礙座位" if a.get("access") else "") if x)
    sheet(wb, "依桌次", ["桌次或區域", "座位", "姓名", "單位", "職稱", "組別", "角色", "餐點與需求", "備註"],
          [[a["table"], a["seat"] if exact[a["table"]] else "自由入座", a["name"], a.get("org", ""), a.get("title", ""), a.get("group", ""),
            ROLE_ZH.get(a.get("role"), ""), diet(a), a.get("note", "")] for a in A], res["title"] + "　工作名單", "內部使用，請勿張貼。")
    if any(diet(a) for a in A):
        kinds = sorted({x for a in A for x in diet(a).split("、") if x})
        rows, total = [], Counter()
        for t in res["tables"]:
            here = [a for a in A if a["table"] == t["id"]]
            c = Counter(x for a in here for x in diet(a).split("、") if x)
            total.update(c)
            rows.append([t["id"], len(here)] + [c.get(k, 0) or "" for k in kinds])
        rows.append(["合計", len(A)] + [total.get(k, 0) for k in kinds])
        sheet(wb, "餐點統計", ["桌次或區域", "人數"] + kinds, rows, res["title"] + "　餐點與需求統計", "可提供餐廳，不含姓名。")
    sheet(wb, "檢查結果", ["類別", "說明"], [list(c) for c in res["checks"]] or [["符合", "沒有漏人、重複或位子不足。"]], res["title"] + "　檢查結果")
    wb.save(path)


def find_list(res, path):
    """報到或張貼用，只有姓名、單位、桌次，不含餐點與備註。"""
    wb = book()
    exact = {t["id"]: t["exact"] for t in res["tables"]}
    many = len(res["tables"]) > 1
    rows = [[a["name"], a.get("org") or a.get("group", ""), a["table"] if many else "", a["seat"] if exact[a["table"]] else ""]
            for a in sorted(res["assignments"], key=lambda a: stroke_key(a["name"]))]
    head = ["姓名", "單位", "桌次或區域", "座位"]
    keep = [j for j in range(4) if any(r[j] != "" for r in rows)]
    sheet(wb, "找座位", [head[j] for j in keep], [[r[j] for j in keep] for r in rows], res["title"] + "　座位查詢", "依姓名筆畫排列")
    wb.save(path)


# ── PDF ──

def pdf_font():
    """這台機器有標楷體就用標楷體，沒有就用現有的中文字型，避免缺字。"""
    try:
        out = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return KAI
    for f in (KAI, "DFKai-SB", "BiauKai", "TW-Kai", "AR PL UKai TW", "Noto Serif CJK TC", "Noto Sans CJK TC"):
        if f in out:
            return f
    return KAI


def to_pdf(src, dst):
    exe = shutil.which("soffice") or shutil.which("libreoffice")
    if not exe:
        return False
    with tempfile.TemporaryDirectory() as t:
        subprocess.run([exe, f"-env:UserInstallation=file://{t}/p", "--headless", "--convert-to", "pdf", "--outdir", t, src],
                       capture_output=True, timeout=300)
        out = os.path.join(t, os.path.splitext(os.path.basename(src))[0] + ".pdf")
        if not os.path.exists(out):
            return False
        shutil.move(out, dst)
    return True


def safe(name):
    return re.sub(r"[^\w\u4e00-\u9fff .-]", "", name).strip() or "座位"
