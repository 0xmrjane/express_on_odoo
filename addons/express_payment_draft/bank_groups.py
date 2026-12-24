from odoo import Command, fields, models
from odoo.exceptions import UserError


P23 = "express_bridge_lab_p23"
P22 = "express_bridge_lab_p22"


class BankGroup(models.Model):
    _name = "express.bank.group"
    _description = "Bank reconciliation history"

    company_id = fields.Many2one("res.company", required=True)
    items = fields.Many2many("express.cash.item", "express_group_item_rel")
    originals = fields.Many2many("account.bank.statement.line", "express_group_original_rel")
    reversals = fields.Many2many("account.bank.statement.line", "express_group_reverse_rel")


class BankWorkflow(models.AbstractModel):
    _inherit = "express.bridge"

    def _groups(self):
        groups = self.env["express.bank.group"].search([("company_id", "=", self.env.company.id)])
        if self.env.cr.dbname in ("express_bridge_lab_p26", "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33"):
            replaced = self.env["express.bank.adjustment"].search([
                ("group_id", "in", groups.ids), ("reversal_id", "!=", False)]).group_id
            groups -= replaced.filtered(lambda g: not g.reversals)
        return groups

    def _bank_group(self, action, target, values, execute=False):
        advanced = self.env.cr.dbname in (P23, "express_bridge_lab_p24", "express_bridge_lab_p25", "express_bridge_lab_p26", "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33")
        partial = action == "partial_undo"
        if not advanced and (self.env.cr.dbname != P22 or partial):
            raise UserError("Unsupported bank operation")
        undo = action in ("unmatch", "partial_undo")
        ids = values.get("ids")
        if (not isinstance(ids, list) or not 2 <= len(ids) <= 201
                or any(type(n) is not int for n in ids) or len(set(ids)) != len(ids)):
            raise UserError("ตรวจรายการที่เลือก")
        rows = self._cash_items().filtered(lambda i: i.id in ids)
        if undo and self.env.cr.dbname in ("express_bridge_lab_p26", "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33") and rows & self._adjustments().group_id.items:
            raise UserError("ใช้เมนูย้อนรายการพร้อมส่วนต่าง")
        bank = rows.filtered("imported")
        books = rows - bank
        if (len(rows) != len(ids) or len(rows.journal_id) != 1 or not bank or not books
                or (not advanced and min(len(bank), len(books)) != 1)
                or any(bool(i.statement_id) != undo for i in rows)
                or len({i.cents > 0 for i in rows}) != 1):
            raise UserError("ใช้รายการสถานะเดียวกัน บัญชีเดียวกัน ทิศทางเดียวกัน และเลือกให้ครบทั้งสองฝั่ง")
        total = sum(bank.mapped("cents"))
        if not total or total != sum(books.mapped("cents")):
            raise UserError("ยอดสองฝั่งไม่ตรงกัน")
        for day in set(rows.mapped("day")):
            self._cash_date(str(day))
        expected = books.line_id
        if (len(expected) != len(books) or len(expected.account_id) != 1
                or any(i.line_id.parent_state != "posted" or i.line_id.reconciled != undo
                       or round(i.line_id.balance * 100) != i.cents
                       or (not undo and round(i.line_id.amount_residual * 100) != i.cents)
                       for i in books)):
            raise UserError("ตรวจยอดบัญชีพักและสถานะการลงบัญชี")
        group = self.env["express.bank.group"]
        if undo:
            group = self._groups().filtered(lambda g: not g.reversals and bank[0] in g.items)
            whole = group.items if group else self._cash_items().filtered(
                lambda i: i.statement_id == bank[0].statement_id)
            if (set(whole.ids) != set(ids) or len(bank.statement_id) != len(bank)
                    or (group and group.originals != bank.statement_id)
                    or any(i.statement_id.journal_id != i.journal_id or i.statement_id.date != i.day
                           or self._statement_cents(i.statement_id) != i.cents
                           or i.statement_id.move_id.state != "posted" or not i.statement_id.is_reconciled
                           for i in bank)):
                raise UserError("ต้องย้อนทั้งกลุ่มเดิมที่ยังปิดยอดอยู่")
        key = ("undo:" + str(min(bank.statement_id.ids)) if undo else "group:" + str(min(ids)))
        if target != key:
            raise UserError("ตรวจสอบกลุ่มอีกครั้ง")

        def describe(side):
            return " + ".join(f"#{i.id} {i.day} {i.reference} {i.cents / 100:,.2f}" for i in side)

        summary = f"{rows.journal_id.code} · {total / 100:,.2f} THB · Statement {describe(bank)} ↔ บัญชี {describe(books)}"
        if undo:
            summary += " · " + ", ".join(bank.statement_id.move_id.mapped("name"))
        if partial:
            selected = values.get("selected")
            if (not group or not isinstance(selected, list) or not 2 <= len(selected) <= len(ids) - 2
                    or any(type(n) is not int or n not in ids for n in selected)
                    or len(set(selected)) != len(selected)):
                raise UserError("เลือกเฉพาะบางรายการภายในกลุ่มเดียวกัน")
            release = rows.filtered(lambda i: i.id in selected)
            removed = release & bank
            released_books = release & books
            amount = sum(removed.mapped("cents"))
            if not amount or amount != sum(released_books.mapped("cents")) or amount == total:
                raise UserError("ยอดที่จะย้อนต้องตรงกันทั้งสองฝั่งและเหลือยอดในกลุ่ม")
            summary = (f"{rows.journal_id.code} · ย้อน {amount / 100:,.2f} THB · Statement "
                       f"{describe(removed)} ↔ บัญชี {describe(released_books)} · "
                       f"คงไว้ {(total - amount) / 100:,.2f} THB · Statement "
                       f"{describe(bank - removed)} ↔ บัญชี {describe(books - released_books)} · "
                       f"เอกสารย้อน {', '.join(removed.statement_id.move_id.mapped('name'))} · "
                       f"เอกสารคงไว้ {', '.join((bank - removed).statement_id.move_id.mapped('name'))}")
            if execute:
                return self._reverse_bank(rows, bank, expected, group, release)
        if not execute:
            return summary
        if undo:
            return self._reverse_bank(rows, bank, expected, group)
        return self._post_group(rows, bank, books, expected)

    def _remember_group(self, rows, statements):
        return self.env["express.bank.group"].create(dict(
            company_id=self.env.company.id, items=[Command.set(rows.ids)],
            originals=[Command.set(statements.ids)]))

    def _bank_leg(self, row, account, partner, reverse=False):
        st = self.env["account.bank.statement.line"].create(dict(
            journal_id=row.journal_id.id, date=row.day, amount=row.cents / (-100 if reverse else 100),
            payment_ref=("REV/" + row.statement_id.move_id.name if reverse else row.reference),
            partner_id=partner.id if len(partner) == 1 else False, counterpart_account_id=account.id))
        if st.date != row.day or st.move_id.state != "posted":
            raise UserError("ตรวจวันที่และสถานะรายการธนาคาร")
        return st

    def _post_group(self, rows, bank, books, expected):
        for row in bank:
            row.statement_id = self._bank_leg(row, expected.account_id, expected.partner_id)
        statements = bank.statement_id
        books.write({"statement_id": statements[0].id})
        counters = statements.move_id.line_ids.filtered(lambda l: l.account_id == expected.account_id)
        lines = expected | counters
        lines.reconcile()
        if any(not l.reconciled for l in lines) or any(not s.is_reconciled for s in statements):
            raise UserError("กระทบยอดไม่สำเร็จ")
        self._remember_group(rows, statements)
        return " / ".join(statements.move_id.mapped("name"))

    def _reverse_bank(self, rows, bank, expected, group, release=None):
        statements = bank.statement_id
        legs = statements | self._bank_offsets(statements)
        counters = legs.move_id.line_ids.filtered(lambda l: l.account_id == expected.account_id)
        lines = counters | expected
        self._check_links(lines, counters, legs)
        group = group or self._remember_group(rows, statements)
        lines.remove_move_reconcile()
        if release:
            # The original clearing links can cross the chosen subset. Reconcile
            # the retained entries again without changing their posted moves.
            keep = rows - release
            kept_bank = bank & keep
            kept_books = keep - kept_bank
            retained = kept_bank.statement_id
            self._close_remaining(retained, kept_books)
            kept_books.write({"statement_id": retained[0].id})
            self._remember_group(keep, retained)
            rows = release
            bank = bank & rows
            group.write(dict(items=[Command.set(rows.ids)], originals=[Command.set(bank.statement_id.ids)]))
        reversals = self.env["account.bank.statement.line"]
        for row in bank:
            st = row.statement_id
            rev = self._bank_leg(row, expected.account_id, st.partner_id, reverse=True)
            offset = (st | rev | self._bank_offsets(st)).move_id.line_ids.filtered(lambda l: l.account_id == expected.account_id)
            offset.reconcile()
            if any(not l.reconciled for l in offset) or not rev.is_reconciled:
                raise UserError("ย้อนรายการไม่สำเร็จ")
            reversals |= rev
        if any(round(i.line_id.amount_residual * 100) != i.cents for i in rows - bank):
            raise UserError("บัญชีพักเปิดไม่ครบ")
        group.reversals = [Command.set(reversals.ids)]
        rows.write({"statement_id": False})
        return "REV " + " / ".join(reversals.move_id.mapped("name"))
