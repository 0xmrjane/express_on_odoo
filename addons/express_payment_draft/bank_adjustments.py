from odoo import Command, fields, models
from odoo.exceptions import UserError

from .treasury import cents


LAB = "express_bridge_lab_p25"
MULTI = "express_bridge_lab_p26"
TYPES = {
    "fee": ("ค่าธรรมเนียมธนาคาร", "620000", "expense", -1),
    "earned": ("ดอกเบี้ยรับ", "451000", "income_other", 1),
    "paid": ("ดอกเบี้ยจ่าย", "621000", "expense", -1),
}


class BankAdjustment(models.Model):
    _name = "express.bank.adjustment"
    _description = "Approved fee and interest reconciliation"

    group_id = fields.Many2one("express.bank.group", required=True, ondelete="restrict")
    clearing_id = fields.Many2one("account.move.line", required=True, ondelete="restrict")
    reversal_id = fields.Many2one("account.move", ondelete="restrict")
    _sql_constraints = [("unique_adjustment", "unique(group_id)", "Already adjusted")]


class BankDifferences(models.AbstractModel):
    _inherit = "express.bridge"

    def _adjustments(self):
        return self.env["express.bank.adjustment"].search([
            ("group_id.company_id", "=", self.env.company.id), ("reversal_id", "=", False)])

    def _adjustment_account(self, code, kind=None):
        account = self.env["account.account"].search([
            ("company_ids", "in", self.env.company.ids), ("code", "=", code), ("deprecated", "=", False)])
        if (len(account) != 1 or (kind and account.account_type != kind)
                or (not kind and not account.reconcile)
                or (account.currency_id and account.currency_id != self.env.company.currency_id)):
            raise UserError(f"ตรวจผังบัญชี {code}")
        return account

    def _difference_request(self, action, target, values, execute=False):
        if self.env.cr.dbname in (MULTI, "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33"):
            return self._multi_difference(action, target, values, execute)
        if action == "reduce_adjustment":
            raise UserError("Unsupported operation")
        if self.env.cr.dbname != LAB:
            raise UserError("Unsupported database")
        ids = values.get("ids")
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 201
                or any(type(i) is not int for i in ids) or len(set(ids)) != len(ids)):
            raise UserError("ตรวจรายการที่เลือก")
        rows = self._cash_items().filtered(lambda i: i.id in ids)
        bank = rows.filtered("imported")
        books = rows - bank
        undo = action == "undo_adjustment"
        if (len(rows) != len(ids) or len(bank) != 1 or len(rows.journal_id) != 1
                or any(bool(r.statement_id) != undo or (r.cents > 0) != (bank.cents > 0) for r in rows)):
            raise UserError("เลือก Statement หนึ่งแถวและรายการบัญชีทิศทางเดียวกันในสมุดเดียวกัน")
        for day in set(rows.mapped("day")):
            self._cash_date(str(day))
        clearing = self._adjustment_account("101403" if bank.cents > 0 else "101404")
        if (len(books.line_id) != len(books) or any(
                b.line_id.account_id != clearing or b.line_id.parent_state != "posted"
                or b.line_id.reconciled != undo or round(b.line_id.balance * 100) != b.cents
                or (not undo and round(b.line_id.amount_residual * 100) != b.cents) for b in books)):
            raise UserError("ยอดบัญชีพักเปลี่ยนแล้ว")
        difference = bank.cents - sum(books.mapped("cents"))
        if not difference:
            raise UserError("ยอดตรงกันแล้ว ให้ใช้การจับคู่ปกติ")
        detail = " + ".join(f"#{b.id} {b.day} {b.reference} {b.cents/100:,.2f}" for b in books)
        summary = (f"{bank.journal_id.code} · {bank.day} Statement #{bank.id} {bank.reference} "
                   f"{bank.cents/100:,.2f} · บัญชี {detail or 'ไม่มีรายการตั้งต้น'} · "
                   f"ส่วนต่าง {difference/100:,.2f} THB")
        if undo:
            st = bank.statement_id
            adj = self._adjustments().filtered(lambda a: st in a.group_id.originals)
            if (len(adj) != 1 or target != f"undo:{st.id}" or adj.group_id.items != rows
                    or adj.group_id.reversals or rows.statement_id != st or st.date != bank.day
                    or st.journal_id != bank.journal_id or st.move_id.state != "posted"
                    or not st.is_reconciled or round(st.amount * 100) != bank.cents):
                raise UserError("กลุ่มส่วนต่างเปลี่ยนแล้ว")
            line = adj.clearing_id
            move = line.move_id
            if (line.account_id != clearing or not line.reconciled or move.state != "posted"
                    or move.date != bank.day or round(line.balance * 100) != difference):
                raise UserError("ตรวจสอบเอกสารส่วนต่าง")
            if not execute:
                parts = " · ".join(f"{l.account_id.code} {l.name} {-l.balance:,.2f}"
                                   for l in move.line_ids - line)
                return f"{summary} · {parts} · ย้อน {st.move_id.name} และ {move.name}"
            result = self._reverse_bank(rows, bank, books.line_id | line, adj.group_id)
            rev = move._reverse_moves([dict(date=bank.day, ref="REV/" + move.name)], cancel=True)
            if rev.state != "posted" or rev.date != bank.day or not line.reconciled:
                raise UserError("ย้อนส่วนต่างไม่สำเร็จ")
            adj.reversal_id = rev
            return f"{result} · {rev.name}"

        if target != f"bank:{bank.id}":
            raise UserError("ตรวจสอบ Statement")
        components = []
        for key, (label, code, kind, sign) in TYPES.items():
            raw = values.get(key)
            if raw in (None, "", 0, "0", "0.00"):
                continue
            amount = cents(raw)
            if amount <= 0:
                raise UserError("กรอกค่าธรรมเนียมและดอกเบี้ยเป็นจำนวนบวก")
            components.append((self._adjustment_account(code, kind), label, sign * amount))
        if sum(n for _, _, n in components) != difference:
            raise UserError("ดอกเบี้ยรับ หักค่าธรรมเนียมและดอกเบี้ยจ่าย ต้องเท่ากับส่วนต่าง")
        if not execute:
            return summary + " · " + " · ".join(
                f"{account.code} {label} {n/100:,.2f}" for account, label, n in components)

        entries = [(clearing, bank.reference, difference)] + [
            (account, label, -n) for account, label, n in components]
        move = self.env["account.move"].create(dict(
            journal_id=self._journal("MISC").id, date=bank.day, ref=f"ADJ/{bank.id}/{bank.reference}",
            line_ids=[Command.create(dict(account_id=a.id, name=label, debit=max(n, 0)/100,
                                          credit=max(-n, 0)/100)) for a, label, n in entries]))
        move.action_post()
        if move.state != "posted" or move.date != bank.day:
            raise UserError("ตรวจวันที่เอกสารส่วนต่าง")
        line = move.line_ids.filtered(lambda l: l.account_id == clearing)
        result = self._post_group(rows, bank, books, books.line_id | line)
        group = self._groups().filtered(lambda g: bank.statement_id in g.originals)
        self.env["express.bank.adjustment"].create(dict(group_id=group.id, clearing_id=line.id))
        return f"{result} · {move.name}"
