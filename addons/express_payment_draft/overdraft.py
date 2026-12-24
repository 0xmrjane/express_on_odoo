"""Bank-specific THB overdraft control for Desktop requests."""
import re

from odoo import api, fields, models
from odoo.exceptions import UserError

from .treasury import BANKS, cents


LAB = ("express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33")
OUTGOING = ("pay", "transfer")
CONTROLLED = OUTGOING + ("od_limit",)


def limit_cents(raw):
    if not re.fullmatch(r"[0-9]{1,8}(?:[.][0-9]{1,2})?", str(raw)):
        raise UserError("กรอกวงเงิน OD เป็นจำนวนบวกหรือศูนย์ ทศนิยมไม่เกินสองตำแหน่ง")
    whole, _, fraction = str(raw).partition(".")
    n = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if n > 2_000_000_000:
        raise UserError("วงเงิน OD สูงสุด 20 ล้านบาท")
    return n


class Overdraft(models.Model):
    _name = "express.bank.overdraft"
    _description = "Approved overdraft by bank journal"
    _log_access = False

    journal_id = fields.Many2one("account.journal", required=True, ondelete="restrict")
    limit_cents = fields.Integer(required=True, default=0)
    _sql_constraints = [
        ("journal_unique", "unique(journal_id)", "One OD limit per journal"),
        ("limit_range", "check(limit_cents between 0 and 2000000000)", "Invalid OD limit"),
    ]


class OverdraftWorkflow(models.AbstractModel):
    _inherit = "express.bridge"

    def _od_journal(self, code):
        if code not in BANKS:
            raise UserError("เลือกบัญชีธนาคาร")
        journal = self._journal(code)
        if journal.type != "bank" or not journal.default_account_id:
            raise UserError("ตรวจสอบสมุดบัญชีธนาคาร")
        return journal

    def _od_lock(self):
        # Touch dedicated control rows in the same order for every decision.
        # Concurrent repeatable-read transactions then conflict and Odoo retries
        # with a fresh snapshot, including pending reservations and bank matches.
        for code in BANKS:
            journal = self._od_journal(code)
            self.env.cr.execute("""
                INSERT INTO express_bank_overdraft (journal_id, limit_cents)
                VALUES (%s, 0) ON CONFLICT (journal_id)
                DO UPDATE SET journal_id = EXCLUDED.journal_id
            """, [journal.id])

    def _od_status(self, code, exclude=None):
        journal = self._od_journal(code)
        policy = self.env["express.bank.overdraft"].search([("journal_id", "=", journal.id)])
        limit = policy.limit_cents or 0
        balance = self._balance(journal.default_account_id)
        outgoing = self.env["express.cash.item"].search([
            ("journal_id", "=", journal.id), ("imported", "=", False),
            ("statement_id", "=", False), ("cents", "<", 0)])
        clearing = -sum(outgoing.mapped("cents"))
        requests = self.env["express.approval"].search([
            ("company_id", "=", self.env.company.id), ("state", "=", "pending"),
            ("action", "in", CONTROLLED)])
        pending = 0
        proposal = None
        for req in requests:
            if req.id == exclude or req.payload.get("bank") != code:
                continue
            if req.action == "od_limit":
                proposal = limit_cents(req.payload["limit"])
            else:
                pending += cents(req.payload["amount"])
        net = balance - clearing - pending
        return dict(code=code, name=journal.name, balance=balance, limit=limit,
                    pending=pending, clearing=clearing, used=max(0, -net),
                    available=net + limit, proposed=proposal)

    def _od_check(self, action, values, exclude=None):
        status = self._od_status(values["bank"], exclude)
        if action == "od_limit":
            available = status["available"] - status["limit"] + limit_cents(values["limit"])
        else:
            available = status["available"] - cents(values["amount"])
        code = status["code"]
        if available < 0:
            return (f"{code} เกินวงเงิน OD {-available/100:,.2f} บาท · "
                    f"พร้อมใช้ก่อนรายการ {status['available']/100:,.2f} บาท")
        return ""

    def _describe(self, action, target, values):
        if self.env.cr.dbname not in LAB or action != "od_limit":
            return super()._describe(action, target, values)
        code = values.get("bank")
        status = self._od_status(code)
        new = limit_cents(values.get("limit"))
        if target != "OD:" + code or status["limit"] == new:
            raise UserError("ตรวจสอบบัญชีและระบุวงเงินใหม่")
        return f"{code} · {status['name']} · OD {status['limit']/100:,.2f} → {new/100:,.2f} THB"

    def _execute_request(self, req):
        if self.env.cr.dbname not in LAB or req.action != "od_limit":
            return super()._execute_request(req)
        journal = self._od_journal(req.payload["bank"])
        policy = self.env["express.bank.overdraft"].search([("journal_id", "=", journal.id)])
        policy.ensure_one()
        policy.limit_cents = limit_cents(req.payload["limit"])
        return f"{journal.code} OD {policy.limit_cents/100:,.2f} THB"

    def _event(self, req, event, note):
        if self.env.cr.dbname in LAB and req.action in CONTROLLED:
            state = self._od_status(req.payload["bank"])
            note += (f" · วงเงิน {state['limit']/100:,.2f} · รออนุมัติ {state['pending']/100:,.2f}"
                     f" · รอกระทบยอด {state['clearing']/100:,.2f} · พร้อมใช้ {state['available']/100:,.2f}")
        return super()._event(req, event, note)

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if self.env.cr.dbname in LAB:
            svc = self._service()
            data["overdraft"] = [svc._od_status(code) for code in BANKS]
            queue = {row["id"]: row for row in data["queue"]}
            for req in svc.env["express.approval"].browse(list(queue)):
                if req.action in CONTROLLED:
                    state = next(s for s in data["overdraft"] if s["code"] == req.payload["bank"])
                    limit = limit_cents(req.payload["limit"]) if req.action == "od_limit" else state["limit"]
                    after = state["available"] + limit - state["limit"]
                    queue[req.id]["od"] = dict(available=after, limit=limit)
        return data
