#!/usr/bin/env python3
# © 2026 米球® Mitchell Chen（陳彥輔）版權所有，以 MIT 授權釋出
"""排座位與做桌牌。

  python3 seating.py import 名單.xlsx -o plan.json          讀 Excel 或 CSV 名單，產生設定檔
  python3 seating.py solve plan.json -o 輸出資料夾          排位、檢查、產生座位圖與名單
  python3 seating.py solve plan.json -o 新資料夾 --prev 舊資料夾/result.json   只動受影響的人
  python3 seating.py cards 輸出資料夾/result.json -o 輸出資料夾 [--style stand|tent|small]
"""
import argparse
import csv
import json
import os
import sys

import engine
import output

HEADS = {
    "name": ("姓名", "名字", "貴賓姓名", "來賓姓名", "name"), "org": ("單位", "公司", "公司名稱", "單位名稱", "機關", "服務單位", "company", "organization"),
    "title": ("職稱", "頭銜", "title"), "group": ("組別", "部門", "分組", "department", "team", "group"),
    "role": ("角色", "身分角色"), "rank": ("次序", "順序", "排序", "順位", "rank"), "meal": ("餐點", "飲食", "葷素", "飲食需求"),
    "note": ("備註", "附註"), "table": ("桌次", "桌號", "指定桌次"), "seat": ("座位", "指定座位"), "side": ("邊別", "哪一方"),
    "main": ("主桌",), "lead": ("主管", "桌長"), "child": ("兒童椅",), "access": ("無障礙", "輪椅", "行動不便"),
    "card": ("桌牌稱呼", "桌牌姓名", "桌牌文字"),
}
YES = {"是", "有", "v", "V", "y", "Y", "yes", "true", "TRUE", "True", "1", "○", "✓", "●"}


def read_table(path, tab=None):
    if path.lower().endswith((".csv", ".tsv", ".txt")):
        for enc in ("utf-8-sig", "cp950"):
            try:
                with open(path, encoding=enc, newline="") as f:
                    raw = f.read()
                break
            except UnicodeDecodeError:
                continue
        else:
            raise engine.PlanError("這個檔的文字編碼讀不出來，請另存成 UTF-8 或 Excel。")
        return [r for r in csv.reader(raw.splitlines(), delimiter="\t" if raw.count("\t") > raw.count(",") else ",")]
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True, read_only=True)
    ws = wb[tab] if tab else wb.worksheets[0]
    return [["" if v is None else v for v in r] for r in ws.iter_rows(values_only=True)]


def cmd_import(a):
    rows = read_table(a.file, a.sheet)
    norm = lambda v: str(v).strip().replace(" ", "").replace("　", "").lower()
    for h, r in enumerate(rows[:15]):
        cols = {}
        for j, v in enumerate(r):
            for key, names in HEADS.items():
                if norm(v) in names and key not in cols:
                    cols[key] = j
        if "name" in cols:
            break
    else:
        raise engine.PlanError("前 15 列找不到「姓名」欄。請確認標題列，或直接把名單寫進設定檔。")
    guests, last = [], {}
    for r in rows[h + 1:]:
        g = {}
        for k, j in cols.items():
            v = r[j] if j < len(r) else ""
            if isinstance(v, float) and v.is_integer():
                v = int(v)
            if isinstance(v, str):
                v = v.strip()
            if v in ("", None):
                continue
            if k in ("main", "lead", "child", "access"):
                if str(v) in YES:
                    g[k] = True
            elif k == "table":
                g[k] = f"第 {v} 桌" if str(v).isdigit() else ("主桌" if str(v) in ("主", "0") else str(v))
            elif k in ("rank", "seat"):
                g[k] = v
            else:
                g[k] = str(v)
        if g.get("meal") in ("葷", "葷食", "一般", "無"):
            del g["meal"]
        if g.get("name"):
            guests.append({"id": f"p{len(guests) + 1:03d}", **g})
    used = set(cols.values())
    ignored = [str(v) for j, v in enumerate(rows[h]) if str(v).strip() and j not in used]
    plan = {"title": "", "date": "", "venue": "", "door": "", "stage": "", "guests": guests, "together": [], "apart": []}
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    print(f"讀到 {len(guests)} 人，用到的欄位：{'、'.join(str(rows[h][j]) for j in cols.values())}。")
    if ignored:
        print(f"沒有用到的欄位：{'、'.join(ignored)}。")


def make(stem, build, folder, want_pdf):
    """先存可以改的簡報檔（標楷體），再用本機有的字型轉一份 PDF。"""
    path = os.path.join(folder, stem + ".pptx")
    build(path, output.KAI)
    if not want_pdf:
        return
    font = output.pdf_font()
    tmp = os.path.join(folder, "_" + stem + ".pptx")
    build(tmp, font)
    try:
        if not output.to_pdf(tmp, os.path.join(folder, stem + ".pdf")):
            print("這台機器沒有 LibreOffice，沒有產生 PDF，請用簡報檔列印。")
        elif font != output.KAI:
            print(f"{stem}.pdf 用的是 {font}，因為這台機器沒有標楷體；簡報檔是標楷體。")
    finally:
        os.remove(tmp)


def cmd_solve(a):
    plan = engine.load_plan(a.plan)
    prev = None
    if a.prev:
        with open(a.prev, encoding="utf-8") as f:
            prev = json.load(f)
    res = engine.solve(plan, prev)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    make("座位圖", lambda p, font: output.chart(res, p, font, a.paper, a.line2), a.out, not a.no_pdf)
    output.work_list(res, os.path.join(a.out, "工作名單.xlsx"))
    output.find_list(res, os.path.join(a.out, "找座位表.xlsx"))
    print(f"排好 {len(res['assignments'])} 人，{len(res['tables'])} 張桌子或座位區。")
    for t in res["tables"]:
        here = [r for r in res["assignments"] if r["table"] == t["id"]]
        print(f"  {t['id']}（{t['type']}，{t['style']}，{len(here)}/{t['seats']} 席）：" + "、".join(f"{r['seat']}{r['name']}" for r in here))
    for level, msg in res["checks"]:
        print(f"[{level}] {msg}")
    if not res["checks"]:
        print("檢查通過：沒有漏人、重複或位子不足。")
    if prev:
        old = {r["id"]: r for r in prev["assignments"]}
        now = {r["id"]: r for r in res["assignments"]}
        for i in now:
            if i not in old:
                print(f"新增：{now[i]['name']}，{now[i]['table']}第 {now[i]['seat']} 席")
            elif (old[i]["table"], old[i]["seat"]) != (now[i]["table"], now[i]["seat"]):
                print(f"換位：{now[i]['name']}，{old[i]['table']}第 {old[i]['seat']} 席改到{now[i]['table']}第 {now[i]['seat']} 席")
        for i in old:
            if i not in now:
                print(f"取消：{old[i]['name']}，空出{old[i]['table']}第 {old[i]['seat']} 席")
    return 2 if any(c[0] == "要處理" for c in res["checks"]) else 0


def cmd_cards(a):
    with open(a.result, encoding="utf-8") as f:
        res = json.load(f)
    show = set(a.show.split(",")) if a.show else set()
    people = [r for r in res["assignments"] if (not a.table or r["table"] in a.table) and (not a.name or r["name"] in a.name)]
    if a.prev:
        with open(a.prev, encoding="utf-8") as f:
            before = {output.card_item(r, show) for r in json.load(f)["assignments"]}
        people = [r for r in people if output.card_item(r, show) not in before]
    size = tuple(float(x) for x in a.size.lower().split("x")) if a.size else None
    os.makedirs(a.out, exist_ok=True)
    stem = "桌牌_補印" if a.prev or a.name else "桌牌"
    if people:
        items = [output.card_item(r, show) for r in people]
        make(stem, lambda p, font: output.cards(items, p, font, a.style, size, a.logo, not a.one_side), a.out, not a.no_pdf)
        print(f"做好 {len(items)} 人的桌牌。")
    else:
        print("沒有需要印的桌牌。")
    if a.table_signs:
        signs = [("", t["id"], "") for t in res["tables"]]
        make("桌次立牌", lambda p, font: output.cards(signs, p, font, "tent", None, a.logo), a.out, not a.no_pdf)
        print(f"做好 {len(signs)} 張桌次立牌。")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    s = p.add_subparsers(dest="cmd", required=True)
    q = s.add_parser("import")
    q.add_argument("file")
    q.add_argument("-o", "--out", default="plan.json")
    q.add_argument("--sheet")
    q = s.add_parser("solve")
    q.add_argument("plan")
    q.add_argument("-o", "--out", required=True)
    q.add_argument("--prev", help="上一次的 result.json，已經排好的人不動")
    q.add_argument("--paper", choices=["A4", "A3"], default="A4")
    q.add_argument("--line2", choices=["org", "title", "group", "none"], default="org", help="姓名下面那一行放什麼")
    q.add_argument("--no-pdf", action="store_true")
    q = s.add_parser("cards")
    q.add_argument("result")
    q.add_argument("-o", "--out", required=True)
    q.add_argument("--style", choices=["stand", "tent", "small"], default="stand")
    q.add_argument("--size", help="一面的寬x高，公釐，例如 200x100")
    q.add_argument("--show", default="org,title", help="姓名以外要印的：org,title")
    q.add_argument("--logo", help="標誌圖檔（png 或 jpg）")
    q.add_argument("--one-side", action="store_true", help="只印一面")
    q.add_argument("--table", action="append", help="只印這一桌，可重複")
    q.add_argument("--name", action="append", help="只印這個人，可重複")
    q.add_argument("--prev", help="上一次的 result.json，只印新增或內容改過的")
    q.add_argument("--table-signs", action="store_true", help="一起做桌次立牌")
    q.add_argument("--no-pdf", action="store_true")
    a = p.parse_args()
    try:
        return {"import": cmd_import, "solve": cmd_solve, "cards": cmd_cards}[a.cmd](a) or 0
    except (engine.PlanError, ValueError, FileNotFoundError, KeyError) as e:
        print(f"沒有完成：{e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
