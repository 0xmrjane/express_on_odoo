import base64
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from num2words import num2words
from odoo import api, models
from odoo.exceptions import AccessError, UserError

from .statement_files import render


TITLES = {"profit": "งบกำไรขาดทุน", "position": "งบแสดงฐานะการเงิน",
          "vatin": "รายงานภาษีซื้อ", "vatout": "รายงานภาษีขาย",
          "cert": "หนังสือรับรองการหักภาษี ณ ที่จ่าย 50 ทวิ"}
INPUTS = {"serial": "เลขที่หนังสือรับรอง", "payer": "เลขประจำตัวผู้เสียภาษีผู้จ่าย",
          "vendor": "เลขประจำตัวผู้เสียภาษีผู้รับ", "form": "แบบ ภ.ง.ด. / ลำดับ",
          "income": "ประเภทเงินได้", "paid": "วันที่จ่าย", "base": "จำนวนเงินที่จ่าย (บาท)",
          "condition": "เงื่อนไขการหัก", "signed": "ผู้ลงนาม / วันที่ออก"}


class Statements(models.AbstractModel):
    _inherit = "express.bridge"

    def _statement_access(self):
        return self.env.cr.dbname in ("express_bridge_lab_p17", "express_bridge_lab_p18", "express_bridge_lab_p19", "express_bridge_lab_p20", "express_bridge_lab_p21", "express_bridge_lab_p22", "express_bridge_lab_p23", "express_bridge_lab_p24", "express_bridge_lab_p25", "express_bridge_lab_p26", "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33") and self._tax_lab()

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if self._statement_access():
            data["statements"] = {k: self.desktop_statement(k) for k in TITLES}
        return data

    @api.model
    def desktop_statement(self, kind, start="", end="", choice="", details=None, fmt=""):
        if not self._statement_access() or kind not in TITLES:
            raise AccessError("Phase 17 accounting access required")
        try:
            first = date.fromisoformat(start) if start and kind != "position" else date.min
            last = date.fromisoformat(end) if end else date.max
            if first > last:
                raise ValueError()
        except (ValueError, TypeError):
            raise UserError("ตรวจสอบช่วงวันที่")
        scope = [("company_id", "=", self.env.company.id)]
        period = ("ณ " if kind == "position" else (start or "เริ่มต้น") + " ถึง ") + (end or "ล่าสุด")
        info = dict(title=TITLES[kind], company=self.env.company.name, period=period,
                    note="เฉพาะรายการผ่านบัญชี · บาท", rows=[], options=[], inputs={})
        if kind in ("vatin", "vatout"):
            incoming = kind == "vatin"
            types = ["in_invoice", "in_refund"] if incoming else ["out_invoice", "out_refund"]
            docs = self.env["account.move"].search(scope + [
                ("state", "=", "posted"), ("move_type", "in", types),
                ("invoice_date", ">=", first), ("invoice_date", "<=", last)], order="invoice_date,id")
            info.update(columns=["วันที่", "เลขอ้างอิง", "คู่ค้า", "เลขภาษี", "ฐานก่อนภาษี", "VAT", "รวม"],
                        note="ตามวันที่เอกสาร · ใบลดหนี้เป็นลบ · ตรวจเลขภาษีและเลขใบกำกับก่อนใช้จริง")
            totals = [0, 0, 0]
            for m in docs:
                if m.currency_id != self.env.company.currency_id:
                    raise UserError("รองรับเฉพาะ THB")
                sign = -1 if m.move_type.endswith("refund") else 1
                amounts = [sign * round(n * 100) for n in (m.amount_untaxed, m.amount_tax, m.amount_total)]
                totals = [a + b for a, b in zip(totals, amounts)]
                info["rows"].append([str(m.invoice_date), m.ref or m.name, m.partner_id.name,
                                     m.partner_id.vat or "รอตรวจ", *[v / 100 for v in amounts]])
            info["rows"].append(["รวม", "", "", "", *[v / 100 for v in totals]])
        else:
            domain = scope + [("parent_state", "=", "posted"), ("account_id", "!=", False),
                              ("date", ">=", first), ("date", "<=", last)]
            if kind == "cert":
                domain += [("account_id.code", "=", "251100"), ("credit", ">", 0),
                           ("move_id.ref", "=like", "WHT %")]
            lines = self.env["account.move.line"].search(domain, order="date,id")
            if kind == "cert":
                self._certificate(info, lines, choice, details or {})
            else:
                self._financial(info, lines, kind)
        if fmt:
            if fmt not in ("pdf", "xlsx") or not info["rows"]:
                raise UserError("ไม่มีข้อมูลสำหรับส่งออก")
            return base64.b64encode(render(info, fmt)).decode()
        return info

    def _financial(self, info, lines, kind):
        groups = defaultdict(list)
        for account in lines.account_id.sorted("code"):
            category = account.account_type.split("_")[0]
            if category == "off":
                continue
            amount = sum(round(l.balance * 100) for l in lines if l.account_id == account)
            if category in ("income", "liability", "equity"):
                amount = -amount
            groups[category].append([account.code, account.name, amount / 100])
        totals = {g: sum(round(r[2] * 100) for r in groups[g])
                  for g in ("income", "expense", "asset", "liability", "equity")}
        profit = totals["income"] - totals["expense"]
        info["columns"] = ["รหัส", "รายการ", "จำนวนเงิน (บาท)"]
        rows = info["rows"]
        if kind == "profit":
            for g, name in [("income", "รายได้"), ("expense", "ค่าใช้จ่าย")]:
                rows.extend(groups[g])
                rows.append(["", "รวม" + name, totals[g] / 100])
            rows.append(["", "กำไร (ขาดทุน) สุทธิ", profit / 100])
        else:
            for g, name in [("asset", "สินทรัพย์"), ("liability", "หนี้สิน"), ("equity", "ส่วนของเจ้าของ")]:
                rows.extend(groups[g])
                if g == "equity":
                    rows.append(["", "ผลประกอบการสะสมที่ยังไม่ปิดบัญชี", profit / 100])
                    totals[g] += profit
                rows.append(["", "รวม" + name, totals[g] / 100])
            rows.append(["", "รวมหนี้สินและส่วนของเจ้าของ", (totals["liability"] + totals["equity"]) / 100])

    def _certificate(self, info, lines, choice, details):
        info.update(columns=["รายการ", "รายละเอียด"], inputs=INPUTS,
                    note="ฉบับร่างฐานทดลอง · เฉพาะภาษีที่บริษัทหักผู้รับเงิน · ห้ามใช้ยื่นจริง",
                    options=[[str(l.id), l.move_id.name + " · " + l.partner_id.name] for l in lines])
        if not lines:
            return
        line = lines.filtered(lambda l: str(l.id) == choice) if choice else lines[:1]
        if not line:
            raise UserError("เลือกรายการในงวดนี้")
        info["choice"] = str(line.id)
        rows = info["rows"]
        rows.extend([["เลขรายการ / วันที่บันทึก", line.move_id.name + " · " + str(line.date)],
                     ["อ้างอิง", line.move_id.ref]])
        for label, p in [("ผู้มีหน้าที่หักภาษี", self.env.company.partner_id), ("ผู้ถูกหักภาษี", line.partner_id)]:
            rows.extend([[label, p.name], ["ที่อยู่", p.contact_address or "รอตรวจ"]])
        defaults = {"payer": self.env.company.vat, "vendor": line.partner_id.vat}
        for key, label in INPUTS.items():
            value = str(details.get(key) or defaults.get(key) or "").strip()[:150]
            if key == "base" and value:
                try:
                    n = Decimal(value)
                    if not n.is_finite() or n < line.credit or n > 10**12 or n.quantize(Decimal(".01")) != n:
                        raise ValueError()
                    value = float(n)
                except (ValueError, InvalidOperation):
                    raise UserError("ตรวจสอบจำนวนเงินที่จ่าย")
            rows.append([label, value or "รอระบุ"])
        rows.append(["จำนวนภาษีเป็นตัวอักษร", num2words(line.credit, lang="th", to="currency")])
        rows.append(["รวมภาษีที่หักไว้ (บาท)", line.credit])
