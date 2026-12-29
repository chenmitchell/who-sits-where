# © 2026 米球® Mitchell Chen（陳彥輔）版權所有，以 MIT 授權釋出
"""排座位的核心：讀設定、產生座位、分桌、排人、檢查。不畫圖，不需要外部套件。

座標約定（標準圖）：主位在上、面向下方，單位是一個座位框的寬度。
就座者的右手邊等於標準圖的左邊。最後才依門或舞台的實際方向旋轉整張圖。
"""
import json
import math
import random

SIDES = {"bottom": 0, "left": 1, "top": 2, "right": 3}  # 標準圖順時針轉幾個 90 度，正面會落在這一側
ZH = {"下": "bottom", "左": "left", "上": "top", "右": "right"}
ROLE = {"主人": "host", "女主人": "hostess", "主賓": "honor", "主賓配偶": "spouse",
        "主席": "chair", "共同主席": "cochair", "來賓領隊": "visitor_lead", "主方領隊": "host_lead"}
ROLE_ZH = {v: k for k, v in ROLE.items()}
KINDS = ("round", "square", "long", "u", "hollow", "rows", "podium")
STYLES = {
    "round": ("auto", "host_guest", "host_top", "hosts_pair", "west_hosts", "west_facing", "rank"),
    "square": ("auto", "host_guest", "host_top", "rank"),
    "long": ("auto", "internal", "visit", "cochairs", "west_ends", "west_couple", "west_facing", "west_single"),
    "u": ("auto", "center", "cochairs"),
    "hollow": ("auto", "center", "cochairs"),
    "rows": ("auto", "center"),
    "podium": ("auto", "center", "host_center"),
}


class PlanError(Exception):
    """設定寫錯，訊息直接給人看。"""


# ── 座位先後 ──

def center_out(n, right_first_low=True):
    """一排 n 席由正中間往外的索引。low 表示就座者的右手邊是較小的索引。偶數時第一席在中線右側。"""
    if n <= 0:
        return []
    if n % 2:
        c = n // 2
        lo, hi, out = c - 1, c + 1, [c]
    else:
        lo, hi, out = n // 2 - 1, n // 2, []
    while len(out) < n:
        for i in ((lo, hi) if right_first_low else (hi, lo)):
            if 0 <= i < n and len(out) < n:
                out.append(i)
        lo, hi = lo - 1, hi + 1
    return out


def from_seat(n, start, right_low):
    """從 start 這一席開始，右、左交替往外（不含 start）。"""
    out = []
    for j in range(1, n):
        for i in ((start - j, start + j) if right_low else (start + j, start - j)):
            if 0 <= i < n:
                out.append(i)
    return out


def interleave(*lists):
    seen, out = set(), []
    for k in range(max((len(x) for x in lists), default=0)):
        for x in lists:
            if k < len(x) and x[k] is not None and x[k] not in seen:
                seen.add(x[k])
                out.append(x[k])
    return out


def around(a_right, b_right, a_left, b_left):
    """兩位主角各自的右、左逐圈往外。"""
    return interleave(a_right, b_right, a_left, b_left)


def round_seats(n, style):
    """回傳 (座標, 先後, 角色固定位)。索引 0 是裡側正中，順時針遞增。"""
    half = style == "hosts_pair" and n % 2 == 0
    r = max(1.25, n * 1.12 / (2 * math.pi))
    pts = []
    for i in range(n):
        a = 2 * math.pi * (i + (0.5 if half else 0)) / n
        pts.append((r * 1.12 * math.sin(a), -r * math.cos(a)))
    if half:
        order = [k for j in range(n // 2) for k in (n - 1 - j, j)]
        h, w = n // 2, n // 2 - 1
        return pts, [i for i in order if i not in (h, w)], {"host": h, "hostess": w}, r
    order = [0]
    for j in range(1, n // 2 + 1):
        for i in ((n - j) % n, j):
            if i not in order:
                order.append(i)
    if style == "hosts_pair":
        h, w = (n + 1) // 2, (n - 1) // 2
        return pts, [i for i in order if i not in (h, w)], {"host": h, "hostess": w}, r
    opp = n // 2
    ring = range(1, n)
    a_r, a_l = [(-j) % n for j in ring], [j % n for j in ring]
    b_r, b_l = [(opp - j) % n for j in ring], [(opp + j) % n for j in ring]
    if style == "west_hosts":
        rest = [i for i in around(a_r, b_r, a_l, b_l) if i not in (0, opp)]
        return pts, rest, {"hostess": 0, "host": opp}, r
    if style == "west_facing":
        rest = [i for i in around(b_r, a_r, b_l, a_l) if i not in (0, opp)]
        return pts, rest, {"honor": 0, "host": opp}, r
    if style == "host_guest":
        last = order[-1]
        return pts, [i for i in order if i not in (0, last)], {"honor": 0, "host": last}, r
    if style == "host_top":
        return pts, order[1:], {"host": 0}, r
    return pts, order, {}, r


def square_seats(n, style):
    if n not in (4, 8):
        raise PlanError("方桌只支援 4 席或 8 席，其他人數請用圓桌或長桌。")
    if n == 4:
        pts = [(0, -1.1), (-1.3, 0), (1.3, 0), (0, 1.1)]
    else:
        pts = [(-.55, -1.3), (.55, -1.3), (-1.75, -.45), (1.75, -.45), (-1.75, .45), (1.75, .45), (-.55, 1.3), (.55, 1.3)]
    if style == "host_guest":
        return pts, list(range(1, n - 1)), {"honor": 0, "host": n - 1}
    if style == "host_top":
        return pts, list(range(1, n)), {"host": 0}
    return pts, list(range(n)), {}


def make_block(b, people):
    """產生一張桌子或一區座位。"""
    kind = b["type"]
    style = b.get("style", "auto")
    roles = {p.get("role") for p in people}
    n = int(b.get("seats") or max(len(people), 1))
    if n > 1000:
        raise PlanError("一區最多 1000 席。")
    side, aisle = {}, set()
    if style == "auto":
        if kind in ("round", "square"):
            if kind == "round" and {"host", "hostess"} <= roles:
                style = "hosts_pair"
            elif {"host", "honor"} <= roles:
                style = "host_guest"
            else:
                style = "host_top" if "host" in roles else "rank"
        elif {"chair", "cochair"} <= roles and kind in ("long", "u", "hollow"):
            style = "cochairs"
        elif kind == "long":
            visit = roles & {"visitor_lead", "host_lead"} or any(p.get("side") for p in people)
            style = "visit" if visit else "internal"
        else:
            style = "center"
    shapes = []
    if kind == "round":
        pts, order, fixed, r = round_seats(n, style)
        shapes.append(("ellipse", 0, 0, 2 * (r * 1.12 - .72), 2 * (r - .5)))
    elif kind == "square":
        pts, order, fixed = square_seats(n, style)
        shapes.append(("rect", 0, 0, 1.6 if n == 4 else 2.3, 1.3 if n == 4 else 1.9))
    elif kind == "podium" or kind == "rows":
        cols = n if kind == "podium" else int(b.get("cols") or min(12, n))
        aisles = sorted(b.get("aisles") or ([] if kind == "podium" or cols < 8 else [cols // 2]))
        cross = set(b.get("cross_aisles") or [])
        pts, order, y = [], [], 0.0
        for row in range(math.ceil(n / cols)):
            m = min(cols, n - row * cols)
            shift = (cols - m) // 2
            base = len(pts)
            for i in range(m):
                c = i + shift
                if kind == "rows" and (i in (0, m - 1) or c in aisles or c + 1 in aisles):
                    aisle.add(len(pts))
                pts.append(((c - (cols - 1) / 2) * 1.1 + sum(.8 for a in aisles if c >= a) - .4 * len(aisles), -y))
            order += [base + i for i in center_out(m)]
            y += 1.1 + (.8 if row + 1 in cross else 0)
        fixed = {"chair": order[0]}
        if style == "host_center":  # 主持人正中，主賓在他右手邊
            if n < 2:
                raise PlanError(f"{b['id']}：主持人坐正中的坐法至少要兩席。")
            order = [n // 2] + from_seat(n, n // 2, True)  # 雙數時主持人往左一席，主賓才會在他右手邊
            fixed = {"host": order[0], "honor": order[1]}
        order = order[1:] if "chair" in roles and style != "host_center" else order
        if kind == "podium":
            shapes.append(("rect", 0, .75, 1.1 * cols, .45))
    elif kind == "long":
        if style in ("west_ends", "west_single"):
            m = max(1, math.ceil((n - 2) / 2))
            L = 1.1 * m
            left = [(-1.2, (i - (m - 1) / 2) * 1.1) for i in range(m)]
            right = [(1.2, y) for _, y in left][: max(0, n - 2 - m)]
            pts = [(0, -L / 2 - .7), (0, L / 2 + .7)] + left + right
            li, ri = list(range(2, 2 + m)), list(range(2 + m, 2 + m + len(right)))
            shapes.append(("rect", 0, 0, 1.2, L + .4))
            if style == "west_single":
                order, fixed = interleave(li, ri) + [1], {"host": 0}
            else:
                order = around(li, ri[::-1], ri, li[::-1])
                fixed = {"hostess": 0, "host": 1}
        else:
            a = math.ceil(n / 2)
            bot = n - a
            top = [((i - (a - 1) / 2) * 1.1, -1.12) for i in range(a)]
            bottom = [((i - (a - 1) / 2) * 1.1 + (1.1 if bot < a - 1 else 0) * ((a - bot) // 2), 1.12) for i in range(bot)]
            pts = top + bottom
            shapes.append(("rect", 0, 0, 1.1 * a, 1.0))
            tc = (a - 1) // 2
            bc = min(max(tc - (a - bot) // 2 if bot < a - 1 else tc, 0), max(bot - 1, 0))
            if style == "west_couple" and a % 2 == 0 and bot == a:
                tc, bc = a // 2, a // 2 - 1  # 偶數時女主人在圖右、男主人在圖左，兩人的右手邊都多一席
            t_out = from_seat(a, tc, True)
            b_out = [a + i for i in from_seat(bot, bc, False)] if bot else []
            opp = a + bc if bot else None
            if style == "internal":
                order = interleave([tc] + t_out, ([opp] if bot else []) + b_out)
                fixed = {"chair": tc}
                order = order[1:] if "chair" in roles else order
            elif style == "visit":
                fixed = {"visitor_lead": tc, "host_lead": opp}
                order = interleave(t_out, b_out)
                side = {i: ("visitor" if i < a else "host") for i in range(n)}
            elif style == "cochairs":
                order, fixed, side = split_half(pts, center_out(a) + [a + i for i in center_out(bot, False)], center_out(a))
            else:
                ar = [i for i in range(tc - 1, -1, -1)]
                al = [i for i in range(tc + 1, a)]
                br = [a + i for i in range(bc + 1, bot)]
                bl = [a + i for i in range(bc - 1, -1, -1)]
                if style == "west_couple":
                    order, fixed = around(ar, br, al, bl), {"hostess": tc, "host": opp}
                else:
                    order, fixed = around(br, ar, bl, al), {"honor": tc, "host": opp}
    else:  # u, hollow
        base = int(b.get("base") or max(3, round(n / (4 if kind == "hollow" else 3))))
        near = min(base, max(0, n - base)) if kind == "hollow" else 0
        rest = n - base - near
        if rest < 0:
            raise PlanError(f"{b['id']}：主邊席數比總席數多。")
        lc = math.ceil(rest / 2)
        rc = rest - lc
        half = max(base * 1.1 / 2, 1.1)
        pts = [((i - (base - 1) / 2) * 1.1, 0) for i in range(base)]
        order = center_out(base)
        depth = max(lc, 1) * 1.1
        L = [base + i for i in range(lc)]
        R = [base + lc + i for i in range(rc)]
        pts += [(-half - 1.22, 1.5 + i * 1.1) for i in range(lc)] + [(half + 1.22, 1.5 + i * 1.1) for i in range(rc)]
        order += interleave(L, R)
        shapes += [("rect", 0, .85, 2 * half + 1.2, .6), ("rect", -half - .3, .85 + depth / 2, .6, depth + .6),
                   ("rect", half + .3, .85 + depth / 2, .6, depth + .6)]
        if near:
            yb = 1.5 + depth + .9
            order += [len(pts) + i for i in center_out(near, False)]
            pts += [((i - (near - 1) / 2) * 1.1, yb) for i in range(near)]
            shapes.append(("rect", 0, yb - .85, 2 * half + 1.2, .6))
        if style == "cochairs":
            order, fixed, side = split_half(pts, order, center_out(base))
        else:
            fixed = {"chair": order[0]}
            order = order[1:] if "chair" in roles else order
    if len(pts) != n:
        raise PlanError(f"{b['id']}：{kind} 產生 {len(pts)} 席，和指定的 {n} 席不同。請改席數。")
    fixed = {k: v for k, v in fixed.items() if v is not None}
    # 沒有人擔任的角色位，當成一般座位排在最後，不浪費。
    taken = {fixed[r] for r in fixed if r in roles}
    order = [i for i in order if i not in taken]
    order += [i for i in range(n) if i not in order and i not in taken]
    return {"id": b["id"], "type": kind, "style": style, "main": bool(b.get("main")), "points": pts,
            "order": order, "fixed": fixed, "side": side, "shapes": shapes, "aisle": aisle}


def split_half(pts, order, top):
    """兩位主席並坐：右半邊（圖左）給 chair 那一方，另一半給 cochair 那一方。"""
    if len(top) < 2:
        raise PlanError("兩位主席並坐時，主邊至少要兩席。")
    left, right = min(top[:2]), max(top[:2])
    mid = (pts[left][0] + pts[right][0]) / 2
    side = {i: ("chair" if pts[i][0] < mid else "cochair") for i in range(len(pts))}
    return [i for i in order if i not in (left, right)], {"chair": left, "cochair": right}, side


# ── 讀設定 ──

def load_plan(path):
    with open(path, encoding="utf-8") as f:
        plan = json.load(f)
    return normalize(plan)


def normalize(plan):
    for k in ("door", "stage"):
        v = plan.get(k)
        v = ZH.get(v, v) or None
        if v and v not in SIDES:
            raise PlanError(f"{k} 只能是上、下、左、右。")
        plan[k] = v
    if not plan["stage"] and any(b.get("type") in ("podium", "rows") for b in plan.get("blocks") or []):
        plan["stage"] = "top"  # 有台上台下就一定有舞台，沒說就當作在上方。
    guests, seen = [], set()
    for i, g in enumerate(plan.get("guests") or []):
        g = {k: (v.strip() if isinstance(v, str) else v) for k, v in g.items() if v not in (None, "")}
        if not g.get("name"):
            raise PlanError(f"名單第 {i + 1} 筆沒有姓名。")
        g["id"] = str(g.get("id") or f"p{i + 1:03d}")
        if g["id"] in seen:
            raise PlanError(f"名單的編號 {g['id']} 重複。")
        seen.add(g["id"])
        g["role"] = ROLE.get(g.get("role"), g.get("role"))
        if g["role"] and g["role"] not in ROLE_ZH:
            raise PlanError(f"{g['name']} 的角色「{g['role']}」看不懂，可用：{'、'.join(ROLE)}。")
        try:
            g["rank"] = float(g["rank"]) if "rank" in g else None
        except (TypeError, ValueError):
            raise PlanError(f"{g['name']} 的次序「{g['rank']}」不是數字。")
        g["_i"] = i
        guests.append(g)
    if not guests:
        raise PlanError("名單是空的。")
    guests.sort(key=lambda g: (g["rank"] is None, g["rank"] or 0, g["_i"]))
    for i, g in enumerate(guests):
        g["_o"] = i
    plan["guests"] = guests
    ids = {g["id"]: g["id"] for g in guests}
    names = {}
    for g in guests:
        names.setdefault(g["name"], []).append(g["id"])
    for key in ("together", "apart"):
        out = []
        for grp in plan.get(key) or []:
            row = []
            for x in grp:
                if x in ids:
                    row.append(x)
                elif len(names.get(x, [])) == 1:
                    row.append(names[x][0])
                elif x in names:
                    raise PlanError(f"「{x}」有同名的人，請改用編號指定。")
                else:
                    raise PlanError(f"名單裡找不到「{x}」。")
            if len(row) > 1:
                out.append(row)
        plan[key] = out
    if plan.get("banquet") is None and not plan.get("blocks"):
        raise PlanError("要有 banquet（分桌餐會）或 blocks（會議、單桌、台上台下）其中一種。")
    for b in plan.get("blocks") or []:
        if b.get("type") not in KINDS:
            raise PlanError(f"擺法「{b.get('type')}」看不懂，可用：{'、'.join(KINDS)}。")
        if b.get("style", "auto") not in STYLES[b["type"]]:
            raise PlanError(f"{b['type']} 沒有「{b['style']}」這種坐法，可用：{'、'.join(STYLES[b['type']])}。")
    return plan


# ── 分桌 ──

def table_specs(plan):
    """餐會：主桌加其他桌。桌號可跳號。"""
    q = plan["banquet"]
    per = int(q.get("seats_per_table") or 10)
    reserve = int(q.get("reserve_per_table") or 0)
    if not 0 <= reserve < per:
        raise PlanError("每桌預留的位子要比每桌席數少。")
    mains = [g for g in plan["guests"] if is_main(g)]
    main_seats = int(q.get("main_seats") or max(per, len(mains)))
    rest = len(plan["guests"]) - len(mains)
    count = int(q.get("tables") or math.ceil(rest / (per - reserve)))
    spare = int(q.get("spare_tables") or 0)
    skip = {int(x) for x in q.get("skip_numbers") or []}
    out = []
    if mains:
        out.append({"id": "主桌", "type": "round", "seats": main_seats, "style": q.get("main_style", "auto"), "main": True, "cap": main_seats})
    n = 0
    for k in range(count + spare):
        n += 1
        while n in skip:
            n += 1
        out.append({"id": f"第 {n} 桌", "type": "round", "seats": per, "style": "auto", "cap": per - reserve if k < count else 0})
    if len(out) > 200:
        raise PlanError("桌數超過 200 桌，請確認名單和每桌席數。")
    return out


def is_main(g):
    if g.get("table"):
        return g["table"] == "主桌"
    return bool(g.get("main") or g.get("role"))


def assign_tables(plan, specs, keep):
    """把人分到桌。keep 是上次的桌次（人的編號對桌名），有就不動。"""
    q = plan["banquet"]
    mode = q.get("grouping", "by_group")
    if mode not in ("by_group", "mix"):
        raise PlanError("grouping 只能是 by_group（同組坐一起）或 mix（打散）。")
    guests = {g["id"]: g for g in plan["guests"]}
    cap = {s["id"]: s["cap"] for s in specs}
    full = {s["id"]: s["seats"] for s in specs}
    where, fixed = {}, set()
    for g in plan["guests"]:
        t = g.get("table") or keep.get(g["id"]) or ("主桌" if is_main(g) and "主桌" in cap else None)
        if t:
            if t not in cap:
                raise PlanError(f"{g['name']} 指定的「{t}」不存在。")
            where[g["id"]] = t
            fixed.add(g["id"])
    for t in cap:
        cnt = sum(1 for x in where.values() if x == t)
        if cnt > full[t]:
            raise PlanError(f"{t}指定了 {cnt} 人，超過 {full[t]} 席。")
        cap[t] = max(cap[t], cnt)
    parent = {i: i for i in guests}

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x
    for grp in plan["together"]:
        for x in grp[1:]:
            parent[find(x)] = find(grp[0])
    units = {}
    for i in guests:
        units.setdefault(find(i), []).append(i)
    load = {t: 0 for t in cap}
    members = {t: [] for t in cap}

    def put(ids, t):
        for i in ids:
            where[i] = t
            members[t].append(i)
        load[t] += len(ids)

    for i in list(fixed):
        members[where[i]].append(i)
        load[where[i]] += 1
    todo = []
    for u in units.values():
        free = [i for i in u if i not in fixed]
        anchor = [where[i] for i in u if i in fixed]
        if not free:
            continue
        if anchor and load[anchor[0]] + len(free) <= full[anchor[0]]:
            put(free, anchor[0])
            fixed.update(free)
        else:
            todo.append(free)
    grp = lambda i: guests[i].get("group") or guests[i].get("org") or ""
    foes = {}
    for row in plan["apart"]:
        for a in row:
            foes.setdefault(a, set()).update(x for x in row if x != a)
    normal = [s["id"] for s in specs if not s.get("main")] or [s["id"] for s in specs]
    open_ = [t for t in normal if cap[t]]
    floor = max(0, len([i for i in guests if where.get(i) != "主桌"]) // max(1, len(open_)) - 1)  # 每桌人數盡量平均
    lead_on = any(g.get("lead") for g in plan["guests"])

    def cost(t):
        ids = members[t]
        c = 0
        s = set(ids)
        for a in ids:
            if a in foes:
                c += 500 * len(foes[a] & s)
        cnt = {}
        for i in ids:
            k = grp(i)
            if k:
                cnt[k] = cnt.get(k, 0) + 1
        if mode == "by_group":
            c += 6 * max(0, len(cnt) - 1) - sum(v * v for v in cnt.values()) / 10
            c += 25 * sum(1 for v in cnt.values() if v == 1 and len(ids) > 1)
        else:
            c += 4 * sum(v * (v - 1) for v in cnt.values())
        if lead_on and t in normal and ids:
            k = sum(1 for i in ids if guests[i].get("lead"))
            c += 60 if k == 0 else 8 * (k - 1)
        c += .15 * len(ids) ** 2 if mode == "mix" else 0
        if t in open_:
            c += 6 * max(0, floor - len(ids)) ** 2
        return c

    best = lambda u: min(guests[i]["_o"] for i in u)
    if mode == "by_group":
        size, first = {}, {}
        for u in todo:
            k = grp(u[0])
            size[k] = size.get(k, 0) + len(u)
            first[k] = min(first.get(k, 10 ** 9), best(u))
        todo.sort(key=lambda u: (first[grp(u[0])], grp(u[0]), -len(u), best(u)))
    else:
        todo.sort(key=lambda u: (-len(u), best(u)))
    left = []
    for u in todo:
        fit = [t for t in normal if load[t] + len(u) <= cap[t]]
        if not fit:
            left += u
            continue
        scored = []
        for k, t in enumerate(fit):
            before = cost(t)
            members[t] += u
            scored.append((cost(t) - before, k, t))
            del members[t][-len(u):]
        put(u, min(scored)[2])
    # 坐不下預留後的席數時，動用預留位；成組的人拆開才坐得下就拆，檢查會列出來。
    unseated = []
    for i in left:
        fit = [t for t in normal if load[t] < cap[t]] or [t for t in list(cap) if load[t] < full[t]]
        if fit:
            put([i], min(fit, key=lambda t: load[t] - full[t]))
        else:
            unseated.append(i)
    # 局部交換，讓分組、分開、每桌主管更接近要求。固定亂數，同樣的名單每次結果相同。
    movable = [u for u in todo if len({where.get(i) for i in u}) == 1 and u[0] in where]
    rnd = random.Random(7)
    if len(normal) > 1 and movable:
        for _ in range(min(120000, 900 * len(movable))):
            u = rnd.choice(movable)
            a = where[u[0]]
            if rnd.random() < .3:
                v, b = [], rnd.choice(open_ or normal)
            else:
                v = rnd.choice(movable)
                b = where[v[0]]
            if a == b or load[a] - len(u) + len(v) > cap[a] or load[b] - len(v) + len(u) > cap[b]:
                continue
            old = cost(a) + cost(b)
            sa, sb = members[a], members[b]
            members[a] = [i for i in sa if i not in u] + v
            members[b] = [i for i in sb if i not in v] + u
            if cost(a) + cost(b) < old - 1e-9:
                load[a] += len(v) - len(u)
                load[b] += len(u) - len(v)
                for i in u:
                    where[i] = b
                for i in v:
                    where[i] = a
            else:
                members[a], members[b] = sa, sb
    # 次序越前面的人，桌子離主桌越近（只調沒有人被指定的桌）。
    if not keep:
        free = [t for t in normal if members[t] and not any(i in fixed for i in members[t])]
        if len({cap[t] for t in free}) == 1:
            ranked = sorted(free, key=lambda t: min(guests[i]["_o"] for i in members[t]))
            new = {dst: members[src] for dst, src in zip(free, ranked)}
            for t, ids in new.items():
                members[t] = ids
                for i in ids:
                    where[i] = t
    return where, unseated


# ── 排進座位 ──

def fill_block(block, people, keep):
    """依角色、先後、分邊把人放進座位。回傳 人對座位索引、沒位子的人、提醒。"""
    seat_of, used, notes = {}, set(), []
    n = len(block["points"])
    for p in people:
        s = keep.get(p["id"])
        if s is None and p.get("seat") is not None:
            s = int(p["seat"]) - 1
        if s is not None:
            if not 0 <= s < n or s in used:
                raise PlanError(f"{p['name']} 指定的座位 {s + 1} 不存在或已經有人。")
            seat_of[p["id"]] = s
            used.add(s)
    for p in people:
        r = p.get("role")
        if p["id"] not in seat_of and r in block["fixed"] and block["fixed"][r] not in used:
            seat_of[p["id"]] = block["fixed"][r]
            used.add(block["fixed"][r])
    rest = [p for p in people if p["id"] not in seat_of]
    # 主賓、配偶等角色在這種坐法沒有固定位時，排在最前面。
    lead = {"honor": 0, "chair": 0, "visitor_lead": 0, "host_lead": 0, "host": 0, "spouse": 1, "hostess": 1, "cochair": 1}
    rest.sort(key=lambda p: (lead.get(p.get("role"), 2), p["_o"]))
    order = [i for i in block["order"] if i not in used] + [i for i in range(n) if i not in block["order"] and i not in used]
    if block["side"]:
        alias = {"來賓": "visitor", "主方": "host", "甲": "chair", "乙": "cochair"}
        later = []
        for p in rest:
            want = alias.get(p.get("side"), p.get("side"))
            s = next((i for i in order if want and block["side"].get(i) == want), None)
            if s is None:
                later.append(p)
                if want:
                    notes.append(f"{p['name']}那一側坐滿了，改坐另一側。")
            else:
                seat_of[p["id"]] = s
                order.remove(s)
        rest = later
    for p, s in zip(rest, list(order)):
        seat_of[p["id"]] = s
    return seat_of, [p["id"] for p in rest[len(order):]], notes


def neighbours(block):
    pts = block["points"]
    if block["type"] == "round":
        n = len(pts)
        return {i: {(i - 1) % n, (i + 1) % n} - {i} for i in range(n)}
    return {i: {j for j, q in enumerate(pts) if j != i and math.dist(p, q) < 1.35 and (abs(p[1] - q[1]) < .1 or abs(p[0] - q[0]) < .1)
                and not (block["type"] == "rows" and abs(p[1] - q[1]) > .1)} for i, p in enumerate(pts)}


def tune(block, seat_of, people, plan, locked):
    """要坐一起的盡量相鄰、要分開的不相鄰。只移動沒有角色、沒被指定的人，挑次序差最小的換。"""
    nb = neighbours(block)
    info = {p["id"]: p for p in people}
    at = {s: i for i, s in seat_of.items()}
    side = lambda i: block["side"].get(seat_of[i])
    pinned = {i for i in seat_of if info[i].get("role") or i in locked}
    busy = {x for g in plan["together"] for x in g}

    front = {s: k for k, s in enumerate(block["order"])}

    def swap(i, s):
        j, o = at.get(s), seat_of[i]
        seat_of[i], at[s] = s, i
        if j:
            seat_of[j], at[o] = o, j
        else:
            at.pop(o, None)
    pos = front
    gap = lambda i, s: abs(pos.get(seat_of[i], 0) - pos.get(s, 0))
    # 行動不便的人換到靠走道的位子，往後找最近的，不去換前面的貴賓；換好後固定，同伴再靠過來。
    for i in [p["id"] for p in people if p.get("access") and p["id"] in seat_of]:
        if block["aisle"] and i not in pinned and seat_of[i] not in block["aisle"]:
            ok = [s for s in block["aisle"] if at.get(s) not in pinned]
            ok = [s for s in ok if pos.get(s, 0) > pos.get(seat_of[i], 0)] or ok
            if ok:
                swap(i, min(ok, key=lambda s: (gap(i, s), s)))
        if seat_of[i] in block["aisle"]:
            pinned.add(i)
    for grp in plan["together"]:
        ids = sorted((i for i in grp if i in seat_of), key=lambda i: (i not in pinned, info[i]["_o"]))
        for k in range(1, len(ids)):
            a = ids[k]
            done = {s for x in ids[:k] for s in nb[seat_of[x]]}
            if a in pinned or seat_of[a] in done:
                continue
            ok = [s for s in done if at.get(s) not in pinned and at.get(s) not in busy and block["side"].get(s) == side(a)]
            if ok:
                swap(a, min(ok, key=lambda s: (gap(a, s), s)))
    for row in plan["apart"]:
        ids = [i for i in row if i in seat_of]
        for x in range(len(ids)):
            for y in range(x + 1, len(ids)):
                a, b = ids[x], ids[y]
                if seat_of[b] not in nb[seat_of[a]]:
                    continue
                m = b if b not in pinned and b not in busy else a
                if m in pinned:
                    continue
                other = [seat_of[i] for i in ids if i != m]
                ok = [s for s in range(len(block["points"])) if s != seat_of[m] and at.get(s) not in pinned and at.get(s) not in busy
                      and block["side"].get(s) == side(m) and not any(s in nb[o] for o in other) and s not in other]
                if ok:
                    swap(m, min(ok, key=lambda s: (gap(m, s), s)))


def near_door(plan, specs, where):
    """有行動不便的人的桌子，整桌和離門最近的桌子對調，同桌的人不會拆開。"""
    need = [g for g in plan["guests"] if g.get("access") and not is_main(g) and g["id"] in where]
    if not need or not plan["door"]:
        return
    blank = [make_block(s, []) for s in specs]
    place_blocks(plan, blank)
    mid = {b["id"]: [sum(v) / len(b["draw_seats"]) for v in zip(*b["draw_seats"])] for b in blank}
    xs, ys = [m[0] for m in mid.values()], [m[1] for m in mid.values()]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    door = {"bottom": (cx, max(ys) + 3), "top": (cx, min(ys) - 3), "left": (min(xs) - 3, cy), "right": (max(xs) + 3, cy)}[plan["door"]]
    given = {where[g["id"]] for g in plan["guests"] if g.get("table") and g["id"] in where}
    size = {s["id"]: (s["seats"], s["cap"]) for s in specs}
    free = sorted((s["id"] for s in specs if not s.get("main") and s["cap"] and s["id"] not in given), key=lambda t: math.dist(mid[t], door))
    done = set()
    for t in dict.fromkeys(where[g["id"]] for g in need):
        if t not in free:
            continue
        best = next((x for x in free if x not in done and size[x] == size[t]), t)
        done.add(best)
        if best != t:
            for i, v in list(where.items()):
                where[i] = best if v == t else t if v == best else v


def solve(plan, prev=None):
    guests = {g["id"]: g for g in plan["guests"]}
    keep_t, keep_s = {}, {}
    if prev:
        for a in prev["assignments"]:
            if a["id"] in guests and guests[a["id"]]["name"] == a["name"]:
                keep_t[a["id"]] = a["table"]
                keep_s[a["id"]] = a["seat"] - 1
    notes = []
    if plan.get("banquet") is not None:
        specs = table_specs(plan)
        if prev:  # 沿用上次的桌子，新增的桌子接在後面，已經發出去的桌號不變。
            old = {t["id"]: t for t in prev["tables"]}
            specs = [dict(s, seats=max(s["seats"], old.get(s["id"], s)["seats"])) for s in specs]
            have = {s["id"] for s in specs}
            specs += [{"id": t["id"], "type": "round", "seats": t["seats"], "style": t["style"], "main": t["main"], "cap": t["seats"]}
                      for t in prev["tables"] if t["id"] not in have]
            for s in specs:
                if s["id"] in old:
                    s["style"] = old[s["id"]]["style"]
        where, unseated = assign_tables(plan, specs, keep_t)
    else:
        specs = [dict(b) for b in plan["blocks"]]
        for i, b in enumerate(specs):
            b["id"] = b.get("id") or f"第 {i + 1} 區"
        names = [b["id"] for b in specs]
        if len(set(names)) != len(names):
            raise PlanError("座位區的名稱重複。")
        where, unseated = {}, []
        for g in plan["guests"]:
            t = g.get("table") or keep_t.get(g["id"])
            if t:
                if t not in names:
                    raise PlanError(f"{g['name']} 指定的「{t}」不存在。")
                where[g["id"]] = t
        room = [b for b in specs if b["type"] != "podium"] or specs
        for g in plan["guests"]:
            if g["id"] in where:
                continue
            for b in room:
                if not b.get("seats") and b is room[-1] or b.get("seats") and sum(1 for t in where.values() if t == b["id"]) < int(b["seats"]):
                    where[g["id"]] = b["id"]
                    break
            else:
                unseated.append(g["id"])
    if plan.get("banquet") is not None and not prev:
        near_door(plan, specs, where)
    blocks, rows = [], []
    for s in specs:
        people = [g for g in plan["guests"] if where.get(g["id"]) == s["id"]]
        b = make_block(s, people)
        exact = plan.get("banquet") is None or b["main"] or plan["banquet"].get("seat_level") == "all"
        locked = {i for i in keep_s if where.get(i) == s["id"]} | {p["id"] for p in people if p.get("seat") is not None}
        if not exact:  # 自由入座的桌子：同組的人放在相鄰的位子，圖上好找。
            for p in people:
                p["_k"] = (min(q["_o"] for q in people if (q.get("group") or q["id"]) == (p.get("group") or p["id"])), p["_o"])
            line = sorted(people, key=lambda p: p.pop("_k"))
            b["order"] = list(range(len(b["points"])))
            for k, p in enumerate(line):
                p["_o2"], p["_o"] = p["_o"], k
        seat_of, over, more = fill_block(b, people, {i: keep_s[i] for i in locked if i in keep_s})
        if not exact:
            for p in people:
                p["_o"] = p.pop("_o2")
        tune(b, seat_of, people, plan, locked)
        notes += more
        unseated += over
        b["exact"] = exact
        blocks.append(b)
        for i, k in seat_of.items():
            rows.append({"id": i, "table": b["id"], "seat": k + 1})
    place_blocks(plan, blocks)
    order = {b["id"]: k for k, b in enumerate(blocks)}
    rows.sort(key=lambda r: (order[r["table"]], r["seat"]))
    pub = ("name", "org", "title", "group", "meal", "note", "child", "access", "role", "lead", "card")
    for r in rows:
        r.update({k: guests[r["id"]][k] for k in pub if guests[r["id"]].get(k)})
    res = {"title": plan.get("title", "座位圖"), "date": plan.get("date", ""), "venue": plan.get("venue", ""),
           "door": plan["door"], "stage": plan["stage"], "banquet": plan.get("banquet") is not None,
           "tables": [{k: b[k] for k in ("id", "type", "style", "main", "exact", "draw_seats", "draw_shapes")} | {"seats": len(b["points"])} for b in blocks],
           "assignments": rows,
           "unseated": [{"id": i, "name": guests[i]["name"]} for i in unseated]}
    res["checks"] = check(plan, res, blocks) + [("提醒", n) for n in notes]
    return res


# ── 擺到平面圖上 ──

def turn(x, y, k):
    for _ in range(k % 4):
        x, y = -y, x
    return x, y


def extent(b, k=0):
    xs, ys = [], []
    for x, y in b["points"]:
        x, y = turn(x, y, k)
        xs += [x - .52, x + .52]
        ys += [y - .3, y + .3]
    for _, x, y, w, h in b["shapes"]:
        x, y = turn(x, y, k)
        w, h = (h, w) if k % 2 else (w, h)
        xs += [x - w / 2, x + w / 2]
        ys += [y - h / 2, y + h / 2]
    return min(xs), min(ys), max(xs), max(ys)


def place_blocks(plan, blocks):
    front = plan["stage"] or plan["door"] or "bottom"
    k = SIDES[front]
    if plan.get("banquet") is not None:
        n = len(blocks)
        rows = [int(x) for x in plan["banquet"].get("rows") or []]
        if rows and sum(rows) != n:
            raise PlanError(f"rows 加起來是 {sum(rows)} 桌，實際有 {n} 桌。")
        if not rows:
            per = int(plan["banquet"].get("tables_per_row") or (n if n <= 3 else 3 if n <= 9 else 5 if n <= 30 else 7))
            rows = [min(per, n - i) for i in range(0, n, per)]
    else:
        rows = [1] * len(blocks)
        blocks_sorted = sorted(blocks, key=lambda b: b["type"] != "podium")
        blocks = blocks_sorted
    i, y = 0, 0.0
    for r in rows:
        group = blocks[i:i + r]
        i += r
        slot = center_out(len(group))
        line = [None] * len(group)
        for b, s in zip(group, slot):
            line[s] = b
        # 主席台上的人背對舞台、面向台下，和其他人方向相反。
        flips = [2 if b["type"] == "podium" and plan["stage"] else 0 for b in line]
        ext = [extent(b, f) for b, f in zip(line, flips)]
        # 直接用旋轉後的外框留間距，避免橫式名牌框在左右側相撞。
        width = sum(e[2] - e[0] for e in ext) + .9 * (len(line) - 1)
        height = max(e[3] - e[1] for e in ext)
        x = -width / 2
        for b, f, e in zip(line, flips, ext):
            cx = x - e[0]
            cy = (-y - height / 2 if plan["stage"] else y + height / 2) - (e[1] + e[3]) / 2
            x += e[2] - e[0] + .9
            b["draw_seats"] = [turn(px + 0, py + 0, f) for px, py in b["points"]]
            b["draw_seats"] = [[round(v, 3) for v in turn(px + cx, py + cy, k)] for px, py in b["draw_seats"]]
            out = []
            for kind, sx, sy, w, h in b["shapes"]:
                sx, sy = turn(sx, sy, f)
                sx, sy = turn(sx + cx, sy + cy, k)
                w, h = (h, w) if k % 2 else (w, h)
                out.append([kind] + [round(v, 3) for v in (sx, sy, w, h)])
            b["draw_shapes"] = out
        y += height + 1.0


# ── 檢查 ──

def advise_apart(plan, res, a, b):
    """要分開卻同桌：說明原因，能換就指名和誰換。"""
    guests = {g["id"]: g for g in plan["guests"]}
    where = {r["id"]: r["table"] for r in res["assignments"]}
    pair = {a, b}
    if any(pair <= set(g) for g in plan["together"]):
        return "名單同時要求兩人坐一起和分開，請二選一。"
    held = lambda i: bool(guests[i].get("table") or is_main(guests[i]))
    tied = {x for g in plan["together"] for x in g}
    if held(a) and held(b):
        return f"兩人都指定在{where[a]}，請把其中一位改到別桌。"
    others = [t["id"] for t in res["tables"] if not t["main"] and t["id"] != where[a]]
    if not others:
        return "只有一桌可以坐，加一桌才分得開。"
    foes = lambda i: {x for g in plan["apart"] if i in g for x in g} - {i}
    team = lambda i: guests[i].get("group") or guests[i].get("org") or ""
    seat = {t["id"]: t["seats"] for t in res["tables"]}
    mates = lambda t: {i for i, v in where.items() if v == t}
    for m in sorted((i for i in (b, a) if not held(i) and i not in tied), key=lambda i: -guests[i]["_o"]):
        for t in others:
            if len(mates(t)) < seat[t] and not foes(m) & mates(t):
                return f"可以把{guests[m]['name']}移到{t}，那桌還有空位。"
        good = [(team(x) != team(m), guests[x]["_o"], x) for t in others for x in mates(t)
                if not held(x) and x not in tied and not foes(m) & (mates(t) - {x}) and not foes(x) & (mates(where[m]) - {m})]
        if good:
            x = min(good)[2]
            return f"可以把{guests[m]['name']}和{where[x]}的{guests[x]['name']}對調。"
    return "兩人都有同伴要一起坐，請放寬其中一項，或加一桌。"


def room_advice(plan, res, n):
    if res["banquet"]:
        per = int(plan["banquet"].get("seats_per_table") or 10)
        k = len([t for t in res["tables"] if not t["main"]]) or 1
        return f"可以加 {math.ceil(n / per)} 桌，或每桌多坐 {math.ceil(n / k)} 人。"
    t = max(res["tables"], key=lambda t: (t["type"] != "podium", t["seats"]))
    return f"可以把{t['id']}從 {t['seats']} 席加到 {t['seats'] + n} 席。"


def advise_together(plan, res, ids):
    guests = {g["id"]: g for g in plan["guests"]}
    given = {guests[i].get("table") or ("主桌" if res["banquet"] and is_main(guests[i]) else None) for i in ids} - {None}
    if len(given) > 1:
        return f"他們分別指定在{'、'.join(sorted(given))}，請改成同一桌。"
    if given:
        return f"有人指定在{given.pop()}，那桌坐不下全部的人，請加席或讓同伴一起換桌。"
    most = max(t["seats"] for t in res["tables"])
    if len(ids) > most:
        return f"這一組有 {len(ids)} 人，一桌最多 {most} 席，請分成兩桌相鄰。"
    return "剩下的空位不連在同一桌，加一桌或每桌多一席就排得下。"


OPP = {"bottom": "top", "top": "bottom", "left": "right", "right": "left"}


def check(plan, res, blocks):
    """每一條都用程式算。層級：要處理、提醒。"""
    out = []
    must = lambda s: out.append(("要處理", s))
    tip = lambda s: out.append(("提醒", s))
    rows = res["assignments"]
    guests = {g["id"]: g for g in plan["guests"]}
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)):
        must("有人被排了兩次。")
    if len({(r["table"], r["seat"]) for r in rows}) != len(rows):
        must("有座位排了兩個人。")
    missing = set(guests) - set(ids)
    if missing:
        must(f"位子不夠，還有 {len(missing)} 人沒有座位：{'、'.join(guests[i]['name'] for i in sorted(missing, key=lambda i: guests[i]['_o']))}。" + room_advice(plan, res, len(missing)))
    by_name = {}
    for g in plan["guests"]:
        by_name.setdefault((g["name"], g.get("org", "")), []).append(g)
    for (n, o), v in by_name.items():
        if len(v) > 1:
            must(f"名單上「{n}」{'（' + o + '）' if o else ''}出現 {len(v)} 次，請確認是同名還是重複。")
    names = {}
    for g in plan["guests"]:
        names.setdefault(g["name"], []).append(g)
    for n, v in names.items():
        if len(v) > 1 and len({g.get("org", "") for g in v}) == len(v):
            tip(f"有 {len(v)} 位「{n}」，現場請連單位一起核對。")
    where = {r["id"]: r for r in rows}
    bmap = {b["id"]: b for b in blocks}
    for grp in plan["together"]:
        g = [i for i in grp if i in where]
        label = "、".join(guests[i]["name"] for i in g)
        if len({where[i]["table"] for i in g}) > 1:
            must(f"要坐一起的人分到不同桌：{label}。{advise_together(plan, res, g)}")
        elif len(g) > 1:
            nb = neighbours(bmap[where[g[0]]["table"]])
            seen, stack = {g[0]}, [g[0]]
            while stack:
                a = stack.pop()
                for x in g:
                    if x not in seen and where[x]["seat"] - 1 in nb[where[a]["seat"] - 1]:
                        seen.add(x)
                        stack.append(x)
            if len(seen) < len(g):
                tip(f"同桌但沒有連在一起：{label}。")
    for grp in plan["apart"]:
        g = [i for i in grp if i in where]
        for a in range(len(g)):
            for b in range(a + 1, len(g)):
                x, y = where[g[a]], where[g[b]]
                if x["table"] != y["table"]:
                    continue
                near = y["seat"] - 1 in neighbours(bmap[x["table"]])[x["seat"] - 1]
                if res["banquet"]:
                    must(f"要分開的人坐到同一桌：{x['name']}、{y['name']}。{advise_apart(plan, res, g[a], g[b])}")
                elif near:
                    must(f"要分開的人坐在隔壁：{x['name']}、{y['name']}。其他位子都有人固定或人數太少，可以增加席數，或拿掉其中一位的指定座位。")
    leads = any(g.get("lead") for g in plan["guests"])
    for b in blocks:
        here = [r for r in rows if r["table"] == b["id"]]
        if b["type"] in ("round", "square", "long") and len(here) == 13:
            tip(f"{b['id']}剛好 13 人，有些來賓會介意，可以調一位。")
        if res["banquet"] and leads and here and not b["main"] and not any(guests[r["id"]].get("lead") for r in here):
            tip(f"{b['id']}沒有主管照應。")
        roles = {guests[r["id"]].get("role") for r in here}
        for r in b["fixed"]:
            if r not in roles and b["exact"] and b["style"] not in ("internal", "center"):
                tip(f"{b['id']}用的坐法需要指定{ROLE_ZH[r]}，現在沒有。")
    if plan["stage"] and plan["door"] == OPP[plan["stage"]] and any(b["type"] in ("round", "square", "long", "u", "hollow") for b in blocks):
        tip("主位面向舞台，會背對門。舞台與門無法兼顧時通常以舞台為先，若您們習慣面向門，請把舞台那一項拿掉再排。")
    if not plan["stage"] and not plan["door"]:
        tip("沒有說門或舞台在哪一側，圖上先當作門在下方。")
    done, todo = [], []
    for g in plan["guests"]:
        if g.get("access") and g["id"] in where:
            b, r = bmap[where[g["id"]]["table"]], where[g["id"]]
            ok = r["seat"] - 1 in b["aisle"] or (res["banquet"] and plan["door"] and not is_main(g) and not g.get("table"))
            (done if ok else todo).append(f"{g['name']}（{b['id']}）")
    if done:
        tip(f"行動不便的來賓已排到靠走道或靠門的位子，坐輪椅的請先移開椅子：{'、'.join(done)}。")
    if todo:
        tip(f"行動不便的來賓座位是依座次或指定排的，沒有自動更動，請確認進出方便：{'、'.join(todo)}。")
    return out
