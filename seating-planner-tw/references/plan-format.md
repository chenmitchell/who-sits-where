# 設定檔格式

## 共用欄位

| 欄位 | 內容 |
|---|---|
| `title`、`date`、`venue` | 印在座位圖上的標題、日期、地點 |
| `door`、`stage` | 門、舞台在圖的哪一側：`上`、`下`、`左`、`右`，沒有就留空 |
| `guests` | 名單，先後就是禮賓次序 |
| `together` | 要坐一起的人，例如 `[["王小明","李小華"]]` |
| `apart` | 要分開的人。分桌餐會指不同桌，會議指不坐隔壁 |

有舞台時主位面向舞台，沒有舞台時主位面向門。

## 每個人的欄位

只有 `name` 必填。

| 欄位 | 內容 |
|---|---|
| `id` | 編號，換人時靠它認人。同名的人要用編號指定 |
| `org`、`title`、`group` | 單位、職稱、部門或組別 |
| `role` | `主人`、`女主人`、`主賓`、`主賓配偶`、`主席`、`共同主席`、`來賓領隊`、`主方領隊` |
| `rank` | 次序數字，小的在前。沒寫就照名單順序，排在有寫的後面 |
| `side` | 來訪會議用 `來賓`、`主方`；兩位主席用 `甲`（主席那一方）、`乙`（共同主席那一方） |
| `main` | `true` 表示坐主桌 |
| `lead` | `true` 表示主管或桌長，會分散到各桌 |
| `table`、`seat` | 指定坐哪一桌、第幾席。`table` 要和桌名完全一樣，例如 `第 3 桌` |
| `card` | 桌牌上要印的稱呼，例如 `Mr. Smith`。沒寫就印姓名。稱呼已含職稱時，桌牌用 `--show org` |
| `access` | `true` 表示行動不便。分桌餐會排到靠門的桌子，台下座位排到靠走道或每排兩端，同伴會跟著坐旁邊。主桌、主席台和有座次的桌子只提醒、不更動 |
| `meal`、`child`、`note` | 餐點、兒童椅、備註。只印在工作名單 |

## 分桌餐會

```json
{
  "title": "公司尾牙", "date": "1 月 15 日", "venue": "範例餐廳",
  "stage": "上", "door": "下",
  "banquet": {
    "seats_per_table": 10,
    "main_seats": 12,
    "reserve_per_table": 1,
    "spare_tables": 1,
    "grouping": "by_group",
    "skip_numbers": [4]
  },
  "guests": [
    {"id": "p001", "name": "王範例", "title": "董事長", "role": "主人", "main": true},
    {"id": "p002", "name": "李範例", "title": "經理", "group": "業務部", "lead": true},
    {"id": "p003", "name": "張範例", "group": "業務部", "meal": "素"}
  ],
  "together": [], "apart": []
}
```

| 欄位 | 預設 | 內容 |
|---|---|---|
| `seats_per_table` | 10 | 每桌席數 |
| `main_seats` | 同上，主桌人多時自動加 | 主桌席數 |
| `tables` | 自動算 | 主桌以外的桌數 |
| `reserve_per_table` | 0 | 每桌預留幾席 |
| `spare_tables` | 0 | 另外備用幾桌，平時留空 |
| `grouping` | `by_group` | `by_group` 同組坐一起，`mix` 打散 |
| `skip_numbers` | 無 | 不使用的桌號 |
| `rows` | 自動 | 每排幾桌，由主桌那排開始，含主桌，例如 `[1, 2, 2]` |
| `tables_per_row` | 自動 | 不寫 `rows` 時每排最多幾桌 |
| `main_style` | `auto` | 主桌坐法，同下面 `round` |
| `seat_level` | 只排主桌 | `all` 表示每桌都排到座位 |

有 `role` 的人預設坐主桌。

## 會議、單桌、台上台下

```json
{
  "title": "說明會", "stage": "上", "door": "下",
  "blocks": [
    {"id": "主席台", "type": "podium", "seats": 3},
    {"id": "來賓席", "type": "rows", "seats": 60, "cols": 12, "aisles": [6]}
  ],
  "guests": [
    {"id": "p001", "name": "王範例", "role": "主席", "table": "主席台"},
    {"id": "p002", "name": "李範例"}
  ]
}
```

`seats` 不寫就等於人數。沒有指定 `table` 的人依次序坐進主席台以外的區。

| `type` | 擺法 | `style` |
|---|---|---|
| `round` | 圓桌 | `host_guest` 主賓面門、主人對坐；`host_top` 主人坐主位；`hosts_pair` 男女主人並坐；`west_hosts` 西式男女主人對坐；`west_facing` 西式主人與主賓對坐；`rank` 只照次序 |
| `square` | 方桌，4 或 8 席 | `host_guest`、`host_top`、`rank` |
| `long` | 長桌 | `internal` 內部會議；`visit` 來訪；`cochairs` 兩位主席；`west_ends` 男女主人坐兩端；`west_couple` 男女主人坐長邊中間；`west_facing` 主人與主賓對坐；`west_single` 主人坐桌端 |
| `u` | ㄇ字型 | `center`、`cochairs`；`base` 指定主邊席數 |
| `hollow` | 口字型 | 同上 |
| `rows` | 劇院型、教室型 | `cols` 每排席數，`aisles` 直走道在第幾席之後，`cross_aisles` 橫走道在第幾排之後 |
| `podium` | 主席台一排 | `center` 最尊的人坐正中；`host_center` 美式，主持人坐正中、主賓在他右邊 |

不寫 `style` 會依角色自動選。
