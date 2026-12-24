import base64
from calendar import monthrange
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError

from .statement_files import render

REPORTS = {"register": "ทะเบียน 50 ทวิ", "pnd3": "ภ.ง.ด.3", "pnd53": "ภ.ง.ด.53",
           "pp30": "ภ.พ.30", "closing": "ปิดงวดบัญชี"}


class Certificate(models.Model):
    _name = "express.tax.certificate"
    _description = "Lab withholding certificate snapshot"
    _order = "id desc"

    company_id = fields.Many2one("res.company", required=True)
    archived_line_id = fields.Many2one("account.move.line", ondelete="restrict")
    line_id = fields.Many2one("account.move.line", ondelete="restrict")
    serial = fields.Char(required=True)
    form = fields.Selection([("3", "PND3"), ("53", "PND53")], required=True)
    paid = fields.Date(required=True)
    snapshot = fields.Json(required=True)
    _sql_constraints = [
        ("one_line", "unique(line_id)", "Already registered"),
        ("one_serial", "unique(company_id,serial)", "Duplicate serial"),
    ]


class Register(models.AbstractModel):
    _inherit = "express.bridge"

    def _phase18(self):
        return self.env.cr.dbname in ("express_bridge_lab_p18", "express_bridge_lab_p19", "express_bridge_lab_p20", "express_bridge_lab_p21", "express_bridge_lab_p22", "express_bridge_lab_p23", "express_bridge_lab_p24", "express_bridge_lab_p25", "express_bridge_lab_p26", "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33") and self._statement_access()

    def _guard_tax(self):
        if not self._phase18():
            raise AccessError("Phase 18 accounting access required")
        self.env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [self.env.company.id])

    def _certificates(self):
        return self.env["express.tax.certificate"].sudo().search([("company_id", "=", self.env.company.id), ("line_id", "!=", False)])

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if self._phase18():
            data["statements"].update({k: self.desktop_statement(k) for k in REPORTS})
            data["taxMonth"] = fields.Date.today().isoformat()[:7]
            lock = self.env.company.fiscalyear_lock_date
            for row in data["ledger"]:
                if lock and row["date"] and row["date"] <= lock and not row["number"]:
                    row["blocked"] = "closed"
        return data

    def _certificate(self, info, lines, choice, details):
        if not self._phase18():
            return super()._certificate(info, lines, choice, details)
        super()._certificate(info, lines, choice, dict(details, serial="อัตโนมัติ"))
        if not lines:
            return
        saved = self._certificates().filtered(lambda c: str(c.line_id.id) == info["choice"])
        if saved:
            info.update(rows=saved.snapshot["rows"], inputs={}, registered=saved.serial,
                        note="ทะเบียนทดลอง · " + saved.serial + " · ห้ามใช้ยื่นจริง")
        else:
            info["inputs"] = {k: v for k, v in info["inputs"].items() if k != "serial"}
            info["inputs"].update(form="แบบ ภ.ง.ด.", rate="อัตรา (%)", paid="วันที่จ่าย")
            info["rows"].insert(-2, ["อัตรา (%)", details.get("rate") or "รอระบุ"])

    def _calculate(self, base, rate):
        try:
            b, r = Decimal(str(base)), Decimal(str(rate))
            if not (0 < b <= 10**12 and 0 < r <= 100 and round(b, 2) == b and round(r, 4) == r):
                raise ValueError()
            tax = (b * r / 100).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)
            if not tax:
                raise ValueError()
            return float(tax)
        except (InvalidOperation, ValueError):
            raise UserError("ตรวจฐานเงินได้และอัตราภาษี")

    @api.model
    def desktop_calculated_wht(self, key, version, base, rate):
        self._guard_tax()
        docs, _ = self._posting_records()
        doc = docs.filtered(lambda m: key == "m" + str(m.id))
        tax = self._calculate(base, rate)
        if not doc or float(base) > doc.amount_untaxed:
            raise UserError("ฐานเกินยอดก่อนภาษี")
        return self.desktop_withhold(key, version, tax)

    @api.model
    def desktop_issue(self, choice, details):
        self._guard_tax()
        details = {k: str(v).strip()[:150] for k, v in details.items()}
        form = details.get("form")
        if not choice or form not in ("3", "53") or not details.get("income"):
            raise UserError("เลือกแบบและระบุประเภทเงินได้")
        try:
            paid = date.fromisoformat(details.get("paid", ""))
        except ValueError:
            raise UserError("ระบุวันที่จ่าย")
        sheet = self.desktop_statement("cert", choice=choice, details=details)
        if sheet.get("registered") or sheet.get("choice") != choice:
            raise UserError("ลงทะเบียนแล้วหรือไม่พบรายการ")
        line = self.env["account.move.line"].browse(int(choice))
        self._check_open(paid)
        tax = self._calculate(details.get("base"), details.get("rate"))
        if paid != line.date or tax != line.credit:
            raise UserError("วันที่หรือยอดภาษีไม่ตรงรายการบัญชี")
        serial = self.env.ref("express_payment_draft.wht_seq").sudo().next_by_id()
        for row in sheet["rows"]:
            if row[0] == "เลขที่หนังสือรับรอง":
                row[1] = serial
        snapshot = dict(rows=sheet["rows"], name=line.partner_id.name, vendor=details.get("vendor", ""),
                        income=details["income"], base=float(details["base"]), rate=float(details["rate"]), tax=tax)
        self.env["express.tax.certificate"].sudo().create(dict(
            company_id=self.env.company.id, line_id=line.id, serial=serial, form=form, paid=paid, snapshot=snapshot))
        return serial

    def _check_open(self, day):
        lock = self.env.company.fiscalyear_lock_date
        if lock and day <= lock:
            raise UserError("ปิดงวดแล้ว")

    def _month(self, month):
        try:
            first = date.fromisoformat(month + "-01")
            return first, first.replace(day=monthrange(first.year, first.month)[1])
        except (TypeError, ValueError):
            raise UserError("เลือกเดือน")

    @api.model
    def desktop_close(self, month, draft_count):
        self._guard_tax()
        first, last = self._month(month)
        self._check_open(last)
        if last >= fields.Date.today():
            raise UserError("ปิดได้เฉพาะเดือนที่สิ้นสุดแล้ว")
        sheet = self.desktop_statement("closing", month)
        if sheet["drafts"] != draft_count or sheet["difference"] or sheet["pending"]:
            raise UserError("ตรวจยอด ร่างคงค้าง และทะเบียนภาษีอีกครั้ง")
        self.env.company.write({"fiscalyear_lock_date": last})
        return True

    @api.model
    def desktop_statement(self, kind, start="", end="", choice="", details=None, fmt=""):
        if kind not in REPORTS:
            return super().desktop_statement(kind, start, end, choice, details, fmt)
        if not self._phase18():
            raise AccessError("Phase 18 only")
        month = start or fields.Date.today().isoformat()[:7]
        first, last = self._month(month)
        company = self.env.company
        info = dict(title=REPORTS[kind], company=company.name, period=month, rows=[], options=[], inputs={},
                    note="สรุปฐานทดลอง · ห้ามใช้ยื่นจริง")
        scope = [("company_id", "=", company.id)]
        rows = info["rows"]
        if kind == "pp30":
            info["columns"] = ["รายการ", "บาท"]
            for key, label in [("vatout", "ขาย"), ("vatin", "ซื้อ")]:
                totals = self.desktop_statement(key, str(first), str(last))["rows"][-1]
                rows.extend([["ยอด" + label, totals[-3]], ["ภาษี" + label, totals[-2]]])
            net = round(rows[1][1] - rows[3][1], 2)
            rows.extend([["ภาษีสุทธิชำระเพิ่ม", max(net, 0)], ["ภาษีซื้อเกิน", max(-net, 0)]])
            info["note"] = "ตามเดือนเอกสาร · สมมติซื้อขาย 7% ทั้งหมด ไม่มีเครดิตยกมา · ห้ามใช้ยื่นจริง"
        else:
            certs = self._certificates()
            domain = scope + [("parent_state", "=", "posted"), ("date", "<=", last)]
            if kind != "closing":
                domain.append(("date", ">=", first))
            lines = self.env["account.move.line"].search(domain)
            pending = lines.filtered(lambda l: l.account_id.code == "251100" and l.credit > 0
                                     and l.id not in certs.line_id.ids)
            info["pending"] = len(pending)
            if kind == "closing":
                drafts = self.env["account.move"].search_count(scope + [("state", "=", "draft"), ("date", "<=", last)])
                info.update(columns=["รายการสะสมถึงสิ้นเดือน", "ค่า"], drafts=drafts,
                            difference=round(sum(lines.mapped("balance")), 2))
                rows.extend([["ล็อกถึง", str(company.fiscalyear_lock_date or "ยังไม่ล็อก")],
                             ["เดบิต", round(sum(lines.mapped("debit")), 2)],
                             ["เครดิต", round(sum(lines.mapped("credit")), 2)],
                             ["รอลงทะเบียน", str(len(pending))], ["Draft ที่จะถูกล็อก", str(drafts)],
                             ["ผลต่าง", info["difference"]]])
            else:
                info["columns"] = ["เลขที่", "วันที่", "แบบ", "ผู้รับ", "เลขภาษี", "เงินได้", "ฐาน", "%", "ภาษี"]
                for c in certs:
                    if first <= c.paid <= last and kind in ("register", "pnd" + c.form):
                        s = c.snapshot
                        rows.append([c.serial, str(c.paid), c.form, s["name"], s["vendor"] or "รอตรวจ",
                                     s["income"], s["base"], s["rate"], s["tax"]])
                rows.append(["รวม", "", "", "", "", "", round(sum(r[6] for r in rows), 2),
                             "", round(sum(r[8] for r in rows), 2)])
                info["note"] += " · ยังไม่ลงทะเบียน " + str(len(pending)) + " รายการ"
        if fmt in ("pdf", "xlsx"):
            return base64.b64encode(render(info, fmt)).decode()
        return info
