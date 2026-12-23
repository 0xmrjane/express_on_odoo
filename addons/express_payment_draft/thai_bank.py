"""Column-driven Thai statement reader. Never infer sign from description."""
import csv
import hashlib
import io
import re
from datetime import date, datetime
from decimal import Decimal

from odoo.exceptions import UserError


def csv_grid(raw, profile=None):
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp874")
    for sep in (",", ";", "\t"):
        rows = []
        for row in csv.reader(io.StringIO(text), delimiter=sep, strict=False):
            if len(rows) >= 250:
                raise UserError("เกิน 250 บรรทัด")
            rows.append(row)
        if any(columns(r, profile) for r in rows[:30]):
            return rows
    raise UserError("ไม่พบหัวตารางธนาคาร")


def key(x):
    return re.sub(r"[\s./_():-]", "", str(x or "").lower())


ALIASES = {
    "day": "date|transaction date|txn date|posting date|date/time|transaction date time|วันที่|วันที่ทำรายการ|วันที่รายการ|วันที่มีผล|วันเวลา|วันที่เวลา|วันที่และเวลา|วันเวลา Date Time|วันที่ทำรายการ Transaction Date",
    "ref": "reference|ref|ref no|ref1|reference no|transaction id|transaction reference|เลขที่อ้างอิง|เลขอ้างอิง|รหัสอ้างอิง|เลขที่รายการ|หมายเลขอ้างอิง|เลขที่อ้างอิง Reference No",
    "amount": "amount|transaction amount|จำนวนเงิน|ยอดเงิน|จำนวนเงินบาท|ยอดเงินบาท",
    "out": "debit|debit amount|withdraw|withdrawal|withdrawals|withdrawal amount|withdrawal debit|ถอน|ถอนเงิน|ยอดถอน|เงินออก|เงินถอน|จำนวนเงินถอน|ถอนเงินบาท|ยอดถอน Withdrawal Debit|ถอนเงิน Withdrawal|หักบัญชี",
    "in": "credit|credit amount|deposit|deposits|deposit amount|deposit credit|ฝาก|ฝากเงิน|ยอดฝาก|เงินเข้า|เงินฝาก|จำนวนเงินฝาก|ฝากเงินบาท|ยอดฝาก Deposit Credit|ฝากเงิน Deposit|เข้าบัญชี",
}
LOOKUP = {key(a): field for field, names in ALIASES.items() for a in names.split("|")}


def columns(row, profile=None):
    lookup = LOOKUP.copy()
    custom = {k: key(v) for k, v in (profile or {}).items() if k in ALIASES and key(v)}
    if custom:
        if len(set(custom.values())) != len(custom):
            raise UserError("ชื่อคอลัมน์ซ้ำ")
        lookup = {name: field for name, field in lookup.items() if field not in custom}
        lookup.update({v: k for k, v in custom.items()})
    pairs = [(lookup[key(x)], i) for i, x in enumerate(row) if key(x) in lookup]
    fields = dict(pairs)
    if "day" in fields and ("amount" in fields or {"in", "out"} <= fields.keys()):
        if len(fields) != len(pairs) or ("amount" in fields and {"in", "out"} & fields.keys()):
            raise UserError("พบคอลัมน์ซ้ำหรือยอดหลายรูปแบบ")
        if custom.keys() <= fields.keys():
            return fields


def iso(value, profile=None):
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    parts = re.fullmatch(r"(\d{1,4})[-/.](\d{1,2})[-/.](\d{1,4})(?:[ T]\d\d?:\d\d(?::\d\d)?)?", str(value).strip())
    if not parts:
        raise ValueError()
    d, m, y = parts.groups()
    if len(d) == 4:
        d, y = y, d
    if len(y) == 2 and (profile or {}).get("year") in ("20", "25"):
        y = profile["year"] + y
    if len(y) != 4:
        raise ValueError()
    year = int(y)
    return date(year - 543 if year >= 2400 else year, int(m), int(d)).isoformat()


def number(x):
    s = str(x if x is not None else "").strip()
    if s in ("", "-"):
        return Decimal(0)
    if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", s):
        raise ValueError()
    return Decimal(s.replace(",", ""))


def normalize(rows, cents, profile=None):
    for pos, row in enumerate(rows[:30]):
        cols = columns(row, profile)
        if cols:
            break
    else:
        raise UserError("ไม่พบวันที่และยอดเงินใน 30 บรรทัดแรก")
    result = []
    for index, row in enumerate(rows[pos + 1:], pos + 2):
        if not any(str(x or "").strip() for x in row):
            continue
        try:
            if len(row) > len(rows[pos]) and any(x for x in row[len(rows[pos]):]):
                raise ValueError()
            day = iso(row[cols["day"]], profile)
            if "amount" in cols:
                amount = number(row[cols["amount"]])
            else:
                plus, minus = (number(row[cols[k]]) for k in ("in", "out"))
                if min(plus, minus) < 0 or bool(plus) == bool(minus):
                    raise ValueError()
                amount = plus - minus
            ref = str(row[cols["ref"]] or "").strip() if "ref" in cols else ""
            if not ref or ref == "-":
                seed = "|".join(str(x or "").strip() for x in row).rstrip("|")
                ref = "AUTO-" + hashlib.sha256(seed.encode()).hexdigest()[:16]
            result.append(dict(day=day, ref=ref, amount=cents(amount) / 100))
        except (ValueError, IndexError, UserError) as exc:
            raise UserError(f"ตรวจวันที่และยอดเงินแถว {index}") from exc
    if not 1 <= len(result) <= 200:
        raise UserError("รองรับ 1–200 รายการ")
    return result
