"""Rebuild the offline audit from reviewed CSV files. No database connection."""
import csv
import json
from pathlib import Path

root = Path(__file__).resolve().parent
labels = dict(menus="คำสั่ง", reports="รายงาน", screens="หน้าจอ", tabs="แท็บ", controls="ฟิลด์",
              forms="แบบพิมพ์", templates="แม่แบบรายงาน", help="คู่มือ", odoo="เมนู Odoo", shortcuts="ปุ่มลัดทั่วไป")
data = {}
for key, label in labels.items():
    with (root / (key + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        header, *rows = csv.reader(f)
    assert rows and all(len(row) == len(header) for row in rows), key
    if "หลักฐาน" in header or "หลักฐานใกล้เคียง" in header:
        for row in rows:
            if row[7 if key == "menus" else 4]:
                assert (root.parents[1] / row[7 if key == "menus" else 4]).is_file()
    data[label] = [header, rows]
menus = data["คำสั่ง"][1]
assert len({m[0] for m in menus}) == len(menus)
assert len({(m[2], m[3]) for m in menus}) == len(menus)
for m in menus:
    assert m[4] in ("งานหลัก", "บางส่วน", "รอเทียบ", "ยังไม่พบ", "ครบ")
    assert m[8] and bool(m[7]) == (m[4] in ("งานหลัก", "บางส่วน", "ครบ"))
    if m[4] == "ครบ":
        assert m[6]
source = (root / "viewer.in").read_text(encoding="utf8")
payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
(root / "index.html").write_text(source.replace("/*DATA*/", payload), encoding="utf8")
for group in ["ทั้งหมด", *dict.fromkeys(m[2] for m in menus)]:
    subset = [m for m in menus if group == "ทั้งหมด" or m[2] == group]
    print(group, len(subset), *(sum(m[4] == s for m in subset)
                                for s in ("ครบ", "งานหลัก", "บางส่วน", "รอเทียบ", "ยังไม่พบ")))

lines = ["# งานที่ยังต้องตรวจหรือพัฒนา", "",
         "แยกตามสถานะของงานใน Express Desktop เปิด [นิยามและขอบเขต](README.md) ก่อนประเมินงาน", ""]
for status in ("ยังไม่พบ", "รอเทียบ", "บางส่วน", "งานหลัก"):
    hits = [m for m in menus if m[4] == status]
    lines += [f"## {status} · {len(hits)} คำสั่ง", "",
              "| ID | หมวด | คำสั่ง | จุดเทียบ | งานถัดไป |", "|---|---|---|---|---|"]
    for m in hits:
        path = m[3].replace("<", "&lt;")
        lines.append(f"| {m[0]} | {m[2]} | {path} | {m[5] or '—'} | {m[8]} |")
    lines.append("")
(root / "gaps.md").write_text("\n".join(lines), encoding="utf8")
