import base64
import csv
import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

import openpyxl
from odoo import api, fields, models, Command
from odoo.exceptions import AccessError, UserError


LAB = "express_bridge_lab_p20"
BANKS = ("BNK1", "BNK2")
LIQUID = BANKS + ("CSH1", "PETTY")
ACTIONS = ("fund", "expense", "return_cash", "receive", "pay", "transfer", "statement")


class CashItem(models.Model):
    _name = "express.cash.item"
    _description = "Approved bank matching item"
    _order = "id desc"

    journal_id = fields.Many2one("account.journal", required=True, ondelete="restrict")
    reference = fields.Char(required=True)
    day = fields.Date(required=True)
    cents = fields.Integer(required=True)
    imported = fields.Boolean(required=True)
    line_id = fields.Many2one("account.move.line", ondelete="restrict")
    statement_id = fields.Many2one("account.bank.statement.line", ondelete="restrict")
    _sql_constraints = [("unique_cash", "unique(journal_id,reference,imported)", "Duplicate bank reference.")]


def cents(value):
    try:
        n = Decimal(str(value))
        if n.is_finite() and 0 < abs(n) <= 20000000 and n == round(n, 2):
            return int(n * 100)
    except (InvalidOperation, ValueError):
        pass
    raise UserError("ตรวจยอด THB ไม่เกิน 20 ล้านบาทและทศนิยมสองตำแหน่ง")


def parse_file(filename, encoded):
    if len(encoded) > 1400000:
        raise UserError("ไฟล์เกิน 1 MB")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if filename.lower().endswith(".xlsx"):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                if sum(z.file_size for z in archive.infolist()) > 8000000:
                    raise UserError("Workbook too large")
            book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, keep_links=False)
            source = book.active
            if (source.max_row or 0) > 201 or (source.max_column or 0) > 3:
                raise UserError("Use three columns and up to 200 rows")
            rows = list(source.iter_rows(values_only=True, max_col=3, max_row=202))
            book.close()
        elif filename.lower().endswith(".csv"):
            rows = list(csv.reader(io.StringIO(raw.decode("utf-8-sig"))))
        else:
            raise ValueError()
        rows = [r for r in rows if any(x is not None and x != "" for x in r)]
        if not 2 <= len(rows) <= 201 or list(rows[0]) != ["date", "reference", "amount"]:
            raise ValueError()
        result = []
        for day, ref, amount in rows[1:]:
            if isinstance(day, datetime):
                day = day.date()
            result.append(dict(day=str(day), ref=str(ref or "").strip(), amount=cents(amount) / 100))
        return result
    except UserError:
        raise
    except Exception as exc:
        raise UserError("ใช้ CSV UTF-8 หรือ XLSX หัวตาราง date,reference,amount") from exc


class Treasury(models.AbstractModel):
    _inherit = "express.bridge"

    def _journal(self, code):
        j = self.env["account.journal"].search([("company_id", "=", self.env.company.id),
                                                ("code", "=", code)])
        if len(j) != 1 or j.currency_id and j.currency_id != self.env.company.currency_id:
            raise UserError("Check lab journal")
        return j

    def _cash_items(self):
        return self.env["express.cash.item"].search([("journal_id.company_id", "=", self.env.company.id)])

    def _balance(self, account):
        lines = self.env["account.move.line"].search([
            ("company_id", "=", self.env.company.id), ("account_id", "=", account.id),
            ("parent_state", "=", "posted")])
        return sum(round(l.balance * 100) for l in lines)

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if self.env.cr.dbname != LAB:
            return data
        svc = self._service()
        journals = [svc._journal(code) for code in LIQUID]
        data["cashbook"] = [dict(code=j.code, name=j.name,
                                 balance=svc._balance(j.default_account_id) / 100) for j in journals]
        data["bankItems"] = [dict(id=i.id, bank=i.journal_id.code, ref=i.reference, day=i.day,
                                  amount=i.cents / 100, imported=i.imported, matched=bool(i.statement_id))
                             for i in svc._cash_items() if i.imported or not i.statement_id]
        accounts = [j.default_account_id.id for j in journals]
        lines = svc.env["account.move.line"].search([
            ("parent_state", "=", "posted"), ("company_id", "=", svc.env.company.id),
            ("account_id", "in", accounts)], order="date desc,id desc")
        transfers = svc.env["express.approval"].search([
            ("company_id", "=", svc.env.company.id), ("state", "=", "approved"),
            ("action", "=", "transfer")]).mapped("target")
        internal = {i.statement_id.move_id.id for i in svc._cash_items()
                    if i.reference in transfers and i.statement_id}
        data["flows"] = [dict(id=l.id, day=l.date, ref=l.move_id.ref or l.name,
                              bank=next(j.code for j in journals if j.default_account_id == l.account_id),
                              internal=l.move_id.id in internal or
                              len(l.move_id.line_ids.filtered(lambda x: x.account_id.id in accounts)) > 1,
                              amount=l.balance) for l in lines]
        return data

    @api.model
    def desktop_bank_preview(self, bank, filename, encoded):
        if self.env.cr.dbname != LAB or "maker" not in self._roles():
            raise AccessError("Cash lab requester required")
        rows = parse_file(filename, encoded)
        self._service()._batch(bank, rows)
        return rows

    def _cash_date(self, day):
        try:
            d = date.fromisoformat(day)
        except (ValueError, TypeError):
            raise UserError("Use YYYY-MM-DD")
        self._check_open(d)
        if d > fields.Date.today():
            raise UserError("Future date")
        return d

    def _batch(self, bank, rows):
        if bank not in BANKS or not 1 <= len(rows) <= 200:
            raise UserError("Check bank and row count")
        seen = set()
        existing = {i.reference for i in self._cash_items() if i.imported and i.journal_id.code == bank}
        for row in rows:
            self._cash_date(row["day"])
            ref = row["ref"]
            if not re.fullmatch(r"[A-Za-z0-9._/-]{1,60}", ref) or ref in existing or ref in seen:
                raise UserError("ซ้ำหรือเลขอ้างอิงไม่ถูกต้อง " + ref)
            seen.add(ref)
            cents(row["amount"])

    def _cash_doc(self, op, key):
        docs, _ = self._posting_records()
        doc = docs.filtered(lambda m: m.state == "posted" and key == "m" + str(m.id)
                            and m.move_type == ("out_invoice" if op == "receive" else "in_invoice"))
        if not doc:
            raise UserError("Select an open bill")
        return doc

    def _describe(self, action, target, values):
        if action not in ACTIONS or self.env.cr.dbname != LAB:
            return super()._describe(action, target, values)
        bank = values.get("bank")
        if action == "statement":
            rows = values["rows"]
            self._batch(bank, rows)
            total = sum(cents(r["amount"]) for r in rows)
            return f"{bank} · {len(rows)} rows · {total / 100:,.2f} THB"
        if not re.fullmatch(r"[A-Za-z0-9._/-]{1,60}", target):
            raise UserError("Use a unique reference")
        if self.env["account.move"].search_count([("company_id", "=", self.env.company.id),
                                                  ("ref", "=", "ED/" + target)]):
            raise UserError("Reference already posted")
        day = self._cash_date(values["day"])
        n = cents(values["amount"])
        if n <= 0:
            raise UserError("Positive amount required")
        if action in ("receive", "pay", "transfer") and bank not in BANKS:
            raise UserError("Select a bank")
        if action in ("receive", "pay"):
            doc = self._cash_doc(action, values.get("bill"))
            if n > round(doc.amount_residual * 100) or day < doc.date:
                raise UserError("Check residual and payment date")
            label = f"{bank} · {doc.ref} · {doc.partner_id.name}"
        elif action == "transfer":
            other = values.get("other")
            if other not in BANKS or other == bank:
                raise UserError("Choose two different banks")
            label = f"{bank} → {other}"
        else:
            source = "CSH1" if action == "fund" else "PETTY"
            if n > self._balance(self._journal(source).default_account_id):
                raise UserError("เงินสดไม่เพียงพอ")
            label = source
        return f"{target} · {day} · {label} · {n / 100:,.2f} THB"

    def _match_item(self, item):
        pair = self.env["express.cash.item"].search([
            ("journal_id", "=", item.journal_id.id), ("reference", "=", item.reference),
            ("day", "=", item.day), ("cents", "=", item.cents), ("statement_id", "=", False)])
        if len(pair) != 2:
            return
        expected = pair.filtered("line_id").line_id
        if not expected or expected.reconciled or round(expected.amount_residual * 100) != item.cents:
            raise UserError("Invalid clearing balance")
        st = self.env["account.bank.statement.line"].create(dict(
            journal_id=item.journal_id.id, date=item.day, amount=item.cents / 100,
            payment_ref=item.reference, partner_id=expected.partner_id.id,
            counterpart_account_id=expected.account_id.id))
        counter = st.move_id.line_ids.filtered(lambda l: l.account_id == expected.account_id)
        (expected + counter).reconcile()
        if not expected.reconciled or not st.is_reconciled or st.date != item.day:
            raise UserError("Statement match failed")
        pair.write({"statement_id": st.id})

    def _execute_request(self, req):
        op, v = req.action, req.payload
        if op not in ACTIONS or self.env.cr.dbname != LAB:
            return super()._execute_request(req)
        items = self.env["express.cash.item"]
        if op == "statement":
            matched = 0
            for row in v["rows"]:
                item = items.create(dict(journal_id=self._journal(v["bank"]).id, imported=True,
                                         reference=row["ref"], day=row["day"], cents=cents(row["amount"])))
                self._match_item(item)
                matched += bool(item.statement_id)
            return f"Matched {matched}/{len(v['rows'])}"
        n = cents(v["amount"])
        partner = False
        bill_line = None
        legs = []
        if op in ("fund", "return_cash", "expense"):
            cash = self._journal("CSH1").default_account_id
            petty = self._journal("PETTY").default_account_id
            debit, credit = (petty, cash) if op == "fund" else (cash, petty)
            if op == "expense":
                debit = self.env["account.account"].search([
                    ("company_ids", "in", self.env.company.ids), ("code", "=", "600000")])
        else:
            def clearing(code):
                return self.env["account.account"].search([
                    ("company_ids", "in", self.env.company.ids), ("code", "=", code)])
            debit, credit = clearing("101403"), clearing("101404")
            if op in ("receive", "pay"):
                doc = self._cash_doc(op, v["bill"])
                partner = doc.partner_id.id
                bill_line = doc.line_ids.filtered(lambda l: l.display_type == "payment_term" and not l.reconciled)
                bill_line.ensure_one()
                before = doc.amount_residual
                if op == "receive":
                    credit = bill_line.account_id
                else:
                    debit = bill_line.account_id
            if op != "pay":
                legs.append((v["other"] if op == "transfer" else v["bank"], debit, n))
            if op != "receive":
                legs.append((v["bank"], credit, -n))
        move = self.env["account.move"].create(dict(
            journal_id=self._journal("MISC").id, ref="ED/" + req.target, date=v["day"],
            line_ids=[Command.create(dict(account_id=a.id, partner_id=partner, name=req.target,
                                          debit=max(0, val) / 100, credit=max(0, -val) / 100))
                      for a, val in [(debit, n), (credit, -n)]]))
        move.action_post()
        if move.state != "posted" or str(move.date) != v["day"]:
            raise UserError("Check posting date")
        if bill_line:
            (bill_line + move.line_ids.filtered(lambda l: l.account_id == bill_line.account_id)).reconcile()
            if round((before - doc.amount_residual) * 100) != n:
                raise UserError("Bill reconciliation failed")
        for bank, account, amount in legs:
            line = move.line_ids.filtered(lambda l: l.account_id == account)
            item = items.create(dict(journal_id=self._journal(bank).id, imported=False, reference=req.target,
                                     day=move.date, cents=amount, line_id=line.id))
            self._match_item(item)
        return move.name
