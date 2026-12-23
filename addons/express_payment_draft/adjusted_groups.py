from odoo import Command, models
from odoo.exceptions import UserError

from .bank_adjustments import TYPES
from .treasury import cents


def positive(raw):
    if raw in (None, "", "0", "0.0", "0.00", 0):
        return 0
    n = cents(raw)
    if n < 0:
        raise UserError("กรอกจำนวนเงินเป็นบวก")
    return n


def charges(values):
    return {k: positive(values.get(k)) * spec[3] for k, spec in TYPES.items()}


def breakdown(parts):
    return " · ".join(f"{TYPES[k][1]} {TYPES[k][0]} {n/100:,.2f}" for k, n in parts.items() if n) or "0.00"


def describe(rows, amounts):
    return " + ".join(f"#{i.id} {i.day} {i.reference} {amounts[i.id]/100:,.2f}"
                      for i in rows if amounts[i.id]) or "—"


class AdjustedGroups(models.AbstractModel):
    _inherit = "express.bridge"

    def _adjusted_parts(self, adj):
        clearing = adj.clearing_id.account_id
        lines = adj.clearing_id.move_id.line_ids
        out = dict.fromkeys(TYPES, 0)
        for line in lines.filtered(lambda l: l.account_id != clearing):
            key = next((k for k, spec in TYPES.items() if spec[1] == line.account_id.code), None)
            if not key or line.balance * TYPES[key][3] >= 0:
                raise UserError("ตรวจประเภทบัญชีส่วนต่าง")
            out[key] -= round(line.balance * 100)
        return out

    def _make_difference(self, bank, clearing, parts):
        # Separate clearing legs also support offsetting charges with zero net.
        entries = []
        for k, n in parts.items():
            if not n:
                continue
            label, code, kind, _ = TYPES[k]
            entries.extend([(clearing, label, n), (self._adjustment_account(code, kind), label, -n)])
        day = max(bank.mapped("day"))
        move = self.env["account.move"].create(dict(
            journal_id=self._journal("MISC").id, date=day, ref=f"ADJ/{min(bank.ids)}",
            line_ids=[Command.create(dict(account_id=a.id, name=label,
                                          debit=max(n, 0)/100, credit=max(-n, 0)/100))
                      for a, label, n in entries]))
        move.action_post()
        if move.state != "posted" or move.date != day:
            raise UserError("ตรวจวันที่ลงบัญชีส่วนต่าง")
        return move.line_ids.filtered(lambda l: l.account_id == clearing)

    def _multi_difference(self, action, target, values, execute):
        ids = values.get("ids")
        if (not isinstance(ids, list) or not 1 <= len(ids) <= 201
                or any(type(i) is not int for i in ids) or len(set(ids)) != len(ids)):
            raise UserError("ตรวจรายการที่เลือก")
        rows = self._cash_items().filtered(lambda i: i.id in ids)
        bank = rows.filtered("imported")
        books = rows - bank
        undo = action != "adjustment"
        if (len(rows) != len(ids) or not bank or len(rows.journal_id) != 1
                or any(bool(i.statement_id) != undo for i in rows)
                or len({i.cents > 0 for i in rows}) != 1):
            raise UserError("ตรวจสถานะ สมุดธนาคาร และทิศทางของรายการ")
        for day in set(rows.mapped("day")):
            self._cash_date(str(day))
        sign = 1 if bank[0].cents > 0 else -1
        account = self._adjustment_account("101403" if sign > 0 else "101404")
        if len(books.line_id) != len(books) or any(
                b.line_id.account_id != account or b.line_id.reconciled != undo
                or b.line_id.parent_state != "posted" or round(b.line_id.balance*100) != b.cents
                or (not undo and round(b.line_id.amount_residual*100) != b.cents) for b in books):
            raise UserError("ตรวจบัญชีพัก")
        difference = sum(bank.mapped("cents")) - sum(books.mapped("cents"))
        amounts = {i.id: i.cents for i in rows}
        day = max(bank.mapped("day"))
        summary = (f"{bank.journal_id.code} · Statement {describe(bank, amounts)} ↔ บัญชี "
                   f"{describe(books, amounts)} · ส่วนต่าง {difference/100:,.2f} THB · ลงวันที่ {day}")
        if not undo:
            parts = charges(values)
            if (target != f"bank:{min(bank.ids)}" or not any(parts.values())
                    or sum(parts.values()) != difference):
                raise UserError("ส่วนต่างไม่ตรงกับยอดค่าธรรมเนียมและดอกเบี้ย")
            for k, n in parts.items():
                if n:
                    self._adjustment_account(*TYPES[k][1:3])
            if not execute:
                return f"{summary} · {breakdown(parts)}"
            extra = self._make_difference(bank, account, parts)
            result = self._post_group(rows, bank, books, books.line_id | extra)
            group = self._groups().filtered(lambda g: g.originals == bank.statement_id)
            self.env["express.bank.adjustment"].create(dict(group_id=group.id, clearing_id=extra[0].id))
            return f"{result} · {extra.move_id.name}"

        statements = bank.statement_id
        adj = self._adjustments().filtered(lambda a: a.group_id.originals == statements)
        if (len(adj) != 1 or adj.group_id.items != rows or adj.group_id.reversals
                or target != f"undo:{min(statements.ids)}" or len(statements) != len(bank)
                or rows.statement_id != statements or any(
                    i.statement_id.date != i.day or i.statement_id.journal_id != i.journal_id
                    or i.statement_id.move_id.state != "posted" or not i.statement_id.is_reconciled
                    or self._statement_cents(i.statement_id) != i.cents for i in bank)):
            raise UserError("กลุ่มส่วนต่างเปลี่ยนแล้ว")
        move = adj.clearing_id.move_id
        extra = move.line_ids.filtered(lambda l: l.account_id == account)
        parts = self._adjusted_parts(adj)
        if (move.state != "posted" or move.date != day or adj.clearing_id not in extra
                or not all(l.reconciled for l in extra) or sum(parts.values()) != difference
                or sum(round(l.balance*100) for l in extra) != difference):
            raise UserError("เอกสารส่วนต่างเปลี่ยนแล้ว")
        summary += f" · {breakdown(parts)} · {move.name} · " + ", ".join(statements.move_id.mapped("name"))
        if action == "undo_adjustment":
            if not execute:
                return summary
            result = self._reverse_bank(rows, bank, books.line_id | extra, adj.group_id)
            return result + " · " + self._cancel_difference(adj)
        cuts = values.get("cuts")
        if not isinstance(cuts, dict) or not set(cuts) <= {str(i) for i in ids}:
            raise UserError("ตรวจแถวที่ย้อน")
        take = {i.id: sign * positive(cuts.get(str(i.id))) for i in rows}
        left = {i.id: i.cents - take[i.id] for i in rows}
        remove = charges(values)
        remain = {k: parts[k] - remove[k] for k in parts}
        if (any(n * sign < 0 for n in left.values())
                or any(abs(remove[k]) > abs(parts[k]) for k in parts)
                or not any(take[i.id] for i in bank) or not any(left[i.id] for i in bank)
                or sum(take[i.id] for i in bank) - sum(take[i.id] for i in books) != sum(remove.values())):
            raise UserError("ยอดย้อนเกินยอดเดิม ไม่สมดุล หรือไม่เหลือ Statement ในกลุ่ม")
        if not execute:
            return (f"ย้อน Statement {describe(bank, take)} ↔ บัญชี {describe(books, take)} · {breakdown(remove)}"
                    f" · คงไว้ Statement {describe(bank, left)} ↔ บัญชี {describe(books, left)} · {breakdown(remain)}"
                    f" · กลุ่มเดิม {summary}")
        return self._reduce_difference(rows, bank, adj, extra, take, remain)

    def _cancel_difference(self, adj):
        move = adj.clearing_id.move_id
        rev = move._reverse_moves([dict(date=move.date, ref="REV/" + move.name)], cancel=True)
        if rev.state != "posted" or rev.date != move.date or not all(
                l.reconciled for l in move.line_ids if l.account_id == adj.clearing_id.account_id):
            raise UserError("กลับรายการส่วนต่างไม่สำเร็จ")
        adj.reversal_id = rev
        return rev.name

    def _reduce_difference(self, rows, bank, adj, extra, take, remain):
        account = extra.account_id
        legs = bank.statement_id | self._bank_offsets(bank.statement_id)
        counters = legs.move_id.line_ids.filtered(lambda l: l.account_id == account)
        lines = counters | rows.line_id | extra
        self._check_links(lines, counters, legs)
        lines.remove_move_reconcile()
        results = [self._cancel_difference(adj)]
        released = rows.filtered(lambda i: take[i.id] == i.cents)
        closed = released & bank
        originals = closed.statement_id
        reversed_st = self.env["account.bank.statement.line"]
        for row in rows:
            amount = take[row.id]
            if not amount:
                continue
            if row not in released:
                child, link = self._split_row(row, amount)
                results.append(child.reference)
                if not row.imported:
                    results.append(child.line_id.move_id.name)
                    continue
            if not row.imported:
                continue
            st = row.statement_id
            rev = self.env["account.bank.statement.line"].create(dict(
                journal_id=row.journal_id.id, date=row.day, amount=-amount/100,
                payment_ref="REV/" + st.move_id.name, partner_id=st.partner_id.id,
                counterpart_account_id=account.id))
            if rev.date != row.day or rev.move_id.state != "posted":
                raise UserError("ตรวจวันที่กลับรายการ")
            results.append(rev.move_id.name)
            if row in released:
                offset = (st | rev | self._bank_offsets(st)).move_id.line_ids.filtered(
                    lambda l: l.account_id == account)
                offset.reconcile()
                if not all(l.reconciled for l in offset):
                    raise UserError("กลับรายการธนาคารไม่ครบ")
                reversed_st |= rev
            else:
                link.write(dict(original_id=st.id, offset_id=rev.id))
        if closed:
            adj.group_id.write(dict(items=[Command.set(released.ids)], originals=[Command.set(originals.ids)],
                                    reversals=[Command.set(reversed_st.ids)]))
        released.write({"statement_id": False})
        keep = rows - released
        retained = bank - closed
        books = keep - retained
        books.write({"statement_id": retained[0].statement_id.id})
        group = self._remember_group(keep, retained.statement_id)
        expected = books.line_id
        if any(remain.values()):
            updated = self._make_difference(retained, account, remain)
            expected |= updated
            self.env["express.bank.adjustment"].create(dict(group_id=group.id, clearing_id=updated[0].id))
            results.append("คงไว้ " + updated.move_id.name)
        self._close_remaining(retained.statement_id, books, expected)
        if (any(self._statement_cents(i.statement_id) != i.cents for i in retained)
                or any(not l.reconciled for l in expected)
                or any(round(b.line_id.amount_residual*100) != b.cents for b in released - closed)):
            raise UserError("ตรวจยอดคงเหลือหลังย้อน")
        return "REV " + " · ".join(results)

    def _adjusted_flows(self, bank, portions):
        # Fill statement dates in order. Opposite-direction charges offset
        # the last date, while each bank row still sums to its net value.
        sign = 1 if bank[0].cents > 0 else -1
        source = [(ref, n, internal) for ref, n, internal in portions if sign*n > 0]
        contra = [p for p in portions if sign*p[1] < 0]
        ordered = bank.sorted(lambda i: (i.day, i.id))
        result = {}
        for row in ordered:
            parts = list(contra) if row == ordered[-1] else []
            need = row.cents - sum(p[1] for p in parts)
            while need and source:
                ref, n, internal = source[0]
                used = sign * min(abs(need), abs(n))
                parts.append((f"{row.reference} · {ref}", used, internal))
                need -= used
                if n == used:
                    source.pop(0)
                else:
                    source[0] = (ref, n-used, internal)
            if need:
                raise UserError("ยอดธนาคารรายวันไม่ตรง")
            result[row.statement_id.move_id.id] = parts
        if source:
            raise UserError("ยอดบัญชีรวมไม่ตรง")
        return result
