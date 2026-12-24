from odoo import Command, fields, models
from odoo.exceptions import UserError

from .treasury import cents

LAB = ("express_bridge_lab_p24", "express_bridge_lab_p25", "express_bridge_lab_p26", "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33")


class BankSlice(models.Model):
    _name = "express.bank.slice"
    _description = "Approved clearing split"

    parent_id = fields.Many2one("express.cash.item", required=True, ondelete="restrict")
    child_id = fields.Many2one("express.cash.item", required=True, ondelete="restrict")
    original_id = fields.Many2one("account.bank.statement.line", ondelete="restrict")
    offset_id = fields.Many2one("account.bank.statement.line", ondelete="restrict")
    _sql_constraints = [("unique_child", "unique(child_id)", "Already split")]


class AmountWorkflow(models.AbstractModel):
    _inherit = "express.bridge"

    def _bank_offsets(self, statements):
        if self.env.cr.dbname not in LAB or not statements:
            return self.env["account.bank.statement.line"]
        return self.env["express.bank.slice"].search([
            ("original_id", "in", statements.ids)]).offset_id

    def _statement_cents(self, st):
        offsets = self._bank_offsets(st)
        if any(o.journal_id != st.journal_id or o.date != st.date or o.move_id.state != "posted"
               or not o.is_reconciled for o in offsets):
            raise UserError("ตรวจสอบรายการกลับยอดเดิม")
        return sum(round(s.amount * 100) for s in st | offsets)

    def _split_row(self, row, amount):
        # Preserve the original clearing entry. A balanced reclassification on
        # the same account gives each portion its own reconcilable line.
        rest = row.cents - amount
        child = row.copy(dict(cents=amount, statement_id=False, line_id=False,
                              reference=f"{row.reference.split('#')[0]}#{row.id}-{self.env['express.bank.slice'].search_count([('parent_id','=',row.id)]) + 1}"))
        if not row.imported:
            old = row.line_id
            if old.reconciled or round(old.amount_residual * 100) != row.cents:
                raise UserError("ยอดบัญชีพักเปลี่ยนแล้ว")
            move = self.env["account.move"].create(dict(
                journal_id=self._journal("MISC").id, date=row.day, ref=f"SPLIT/{row.id}/{child.id}",
                line_ids=[Command.create(dict(account_id=old.account_id.id, partner_id=old.partner_id.id,
                                              name=name, debit=max(0, n)/100, credit=max(0, -n)/100))
                          for name, n in [("CLEAR", -row.cents), ("KEEP", rest), ("OPEN", amount)]]))
            move.action_post()
            clear = move.line_ids.filtered(lambda l: l.name == "CLEAR")
            (old | clear).reconcile()
            if move.date != row.day or not old.reconciled or not clear.reconciled:
                raise UserError("แบ่งบัญชีพักไม่สำเร็จ")
            row.line_id = move.line_ids.filtered(lambda l: l.name == "KEEP")
            child.line_id = move.line_ids.filtered(lambda l: l.name == "OPEN")
        row.cents = rest
        link = self.env["express.bank.slice"].create(dict(parent_id=row.id, child_id=child.id))
        return child, link

    def _amount_request(self, action, target, values, execute=False):
        if self.env.cr.dbname not in LAB:
            raise UserError("Unsupported database")
        n = cents(values.get("amount"))
        if n <= 0:
            raise UserError("กรอกจำนวนเงินเป็นบวก")
        items = self._cash_items()
        row = items.filtered(lambda i: i.id == values.get("row"))
        if len(row) != 1:
            raise UserError("ไม่พบรายการ")
        self._cash_date(str(row.day))
        signed = n if row.cents > 0 else -n

        def detail(i):
            return f"#{i.id} {i.day} {i.reference} {i.cents/100:,.2f} → {(i.cents-signed)/100:,.2f}"

        if action == "split_open":
            if (target != f"bank:{row.id}" or row.statement_id or n >= abs(row.cents)
                    or (not row.imported and (row.line_id.parent_state != "posted"
                        or round(row.line_id.amount_residual * 100) != row.cents))):
                raise UserError("เลือกยอดที่น้อยกว่ายอดเปิด")
            if execute:
                child, _ = self._split_row(row, signed)
                return f"{child.reference} · {child.line_id.move_id.name or 'Statement'}"
            side = "Statement" if row.imported else "บัญชี"
            return f"{row.journal_id.code} · {side} {detail(row)} · แบ่ง {signed/100:,.2f} THB"

        snapshot = self._bank_group("unmatch", target, values)
        rows = items.filtered(lambda i: i.id in values["ids"])
        book = rows.filtered(lambda i: not i.imported and i.id == values.get("book"))
        if (not row.imported or row not in rows or len(book) != 1
                or n >= min(abs(row.cents), abs(book.cents))):
            raise UserError("ยอดย้อนต้องน้อยกว่ายอดทั้งสองแถวในกลุ่ม")
        if not execute:
            return (f"ย้อน {signed/100:,.2f} THB · Statement {detail(row)} · บัญชี {detail(book)}"
                    f" · กลุ่มเดิม {snapshot}")
        bank = rows.filtered("imported")
        books = rows - bank
        st = row.statement_id
        account = book.line_id.account_id
        statements = bank.statement_id
        all_legs = statements | self._bank_offsets(statements)
        counters = all_legs.move_id.line_ids.filtered(lambda l: l.account_id == account)
        lines = counters | books.line_id
        self._check_links(lines, counters, all_legs)
        lines.remove_move_reconcile()
        released, link = self._split_row(row, signed)
        opened, _ = self._split_row(book, signed)
        rev = self.env["account.bank.statement.line"].create(dict(
            journal_id=row.journal_id.id, date=row.day, amount=-signed/100,
            payment_ref=f"REV/{st.move_id.name}/{released.id}", partner_id=st.partner_id.id,
            counterpart_account_id=account.id))
        link.write(dict(original_id=st.id, offset_id=rev.id))
        self._close_remaining(statements, books)
        if (self._statement_cents(st) != row.cents or round(opened.line_id.amount_residual*100) != signed
                or rev.date != row.day or rev.move_id.state != "posted"):
            raise UserError("ตรวจสอบยอดหลังย้อน")
        return f"REV {rev.move_id.name} · {opened.line_id.move_id.name} · {released.reference} / {opened.reference}"

    def _check_links(self, lines, counters, legs):
        links = lines.matched_debit_ids | lines.matched_credit_ids
        if (len(counters) != len(legs) or not all(l.reconciled for l in lines)
                or (links.debit_move_id | links.credit_move_id) != lines):
            raise UserError("การกระทบยอดเปลี่ยนไป กรุณาตรวจสอบใหม่")

    def _close_remaining(self, statements, books, expected=None):
        expected = books.line_id if expected is None else expected
        account = expected.account_id
        for st in statements:
            offsets = self._bank_offsets(st)
            if offsets:
                (st | offsets).move_id.line_ids.filtered(lambda l: l.account_id == account).reconcile()
        lines = expected | statements.move_id.line_ids.filtered(lambda l: l.account_id == account)
        lines.reconcile()
        if not all(l.reconciled for l in lines) or not all(s.is_reconciled for s in statements):
            raise UserError("ยอดส่วนที่คงไว้ยังปิดไม่ครบ")
