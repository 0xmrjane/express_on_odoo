import base64
import io
import re
import zipfile
from datetime import date
from decimal import Decimal, InvalidOperation

import openpyxl
from odoo import api, fields, models, Command
from odoo.exceptions import AccessError, UserError


from .thai_bank import csv_grid, normalize

P21 = "express_bridge_lab_p21"
P33 = "express_bridge_lab_p33"
P31 = "express_bridge_lab_p31"
P30 = "express_bridge_lab_p30"
P29 = "express_bridge_lab_p29"
P28 = "express_bridge_lab_p28"
P27 = "express_bridge_lab_p27"
P26 = "express_bridge_lab_p26"
P25 = "express_bridge_lab_p25"
P24 = "express_bridge_lab_p24"
P23 = "express_bridge_lab_p23"
P22 = "express_bridge_lab_p22"
LAB = ("express_bridge_lab_p20", P21, P22, P23, P24, P25, P26, P27, P28, P29, P30, P31, P33)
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


def parse_file(filename, encoded, profile=None):
    if len(encoded) > 1400000:
        raise UserError("ไฟล์เกิน 1 MB")
    try:
        raw = base64.b64decode(encoded, validate=True)
        if len(raw) > 1000000:
            raise UserError("ไฟล์เกิน 1 MB")
        if filename.lower().endswith(".xlsx"):
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                if sum(z.file_size for z in archive.infolist()) > 8000000:
                    raise UserError("Workbook too large")
            book = openpyxl.load_workbook(io.BytesIO(raw), read_only=True, keep_links=False)
            source = book.active
            try:
                if (source.max_row or 0) > 250 or (source.max_column or 0) > 64:
                    raise UserError("Workbook exceeds 250 rows or 64 columns")
                rows = list(source.iter_rows(values_only=True, max_col=64, max_row=251))
                if len(rows) > 250:
                    raise UserError("เกิน 250 บรรทัด")
            finally:
                book.close()
        elif filename.lower().endswith(".csv"):
            rows = csv_grid(raw, profile)
        else:
            raise ValueError()
        return normalize(rows, cents, profile)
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
        if self.env.cr.dbname not in LAB:
            return data
        svc = self._service()
        journals = [svc._journal(code) for code in LIQUID]
        data["bankReview"] = self.env.cr.dbname in (P21, P22, P23, P24, P25, P26, P27, P28, P29, P30, P31, P33)
        data["cashbook"] = [dict(code=j.code, name=j.name,
                                 balance=svc._balance(j.default_account_id) / 100) for j in journals]
        data["bankItems"] = [dict(id=i.id, bank=i.journal_id.code, ref=i.reference, day=i.day,
                                  amount=i.cents / 100, imported=i.imported, matched=bool(i.statement_id))
                             for i in svc._cash_items() if i.imported or not i.statement_id]
        data["bankGroups"] = self.env.cr.dbname in (P22, P23, P24, P25, P26, P27, P28, P29, P30, P31, P33)
        data["bankMany"] = self.env.cr.dbname in (P23, P24, P25, P26, P27, P28, P29, P30, P31, P33)
        data["bankAmounts"] = self.env.cr.dbname in (P24, P25, P26, P27, P28, P29, P30, P31, P33)
        data["bankDifferences"] = self.env.cr.dbname in (P25, P26, P27, P28, P29, P30, P31, P33)
        data["multiCharges"] = self.env.cr.dbname in (P26, P27, P28, P29, P30, P31, P33)
        limits = {}
        adjustments = {}
        if data["bankDifferences"]:
            for adj in svc._adjustments():
                if data["multiCharges"]:
                    parts = svc._adjusted_parts(adj)
                    lines = adj.clearing_id.move_id.line_ids.filtered(
                        lambda l: l.account_id != adj.clearing_id.account_id)
                    for st in adj.group_id.originals:
                        limits[st.id] = {k: abs(v) for k, v in parts.items()}
                        adjustments[st.id] = [(l.name, -round(l.balance * 100), False) for l in lines]
                    continue
                lines = adj.clearing_id.move_id.line_ids - adj.clearing_id
                adjustments[adj.group_id.originals.id] = [
                    (line.name, -round(line.balance * 100), False) for line in lines]
        items = svc._cash_items()
        groups = svc._groups() if data["bankGroups"] else []
        reversed_moves = set()
        if data["bankAmounts"]:
            slices = svc.env["express.bank.slice"].search([("parent_id.journal_id.company_id", "=", svc.env.company.id)])
            reversed_moves.update(slices.offset_id.move_id.ids)
        members = {}
        for g in groups:
            if g.reversals:
                reversed_moves.update((g.originals | g.reversals).move_id.ids)
            else:
                for st in g.originals:
                    members[st.id] = g.items
        for row in data["bankItems"]:
            if row["matched"]:
                st = items.browse(row["id"]).statement_id
                peers = members.get(st.id) or items.filtered(lambda i: i.statement_id == st)
                row["peer"] = " + ".join(f"{i.day} · {i.reference}" for i in peers if not i.imported)
                if st.id in adjustments:
                    row["adjustment"] = " · ".join(f"{label} {n/100:,.2f}" for label, n, _ in adjustments[st.id])
                if st.id in limits:
                    row["limits"] = limits[st.id]
                if st.id in limits or (data["bankMany"] and sum(1 for i in peers if i.imported) > 1 and len(peers.line_id) > 1):
                    row["parts"] = [dict(id=i.id, ref=i.reference, day=i.day, cents=i.cents,
                                         imported=i.imported) for i in peers]
                if data["bankAmounts"]:
                    row["books"] = [dict(id=i.id, ref=i.reference, cents=i.cents) for i in peers if not i.imported]
                row["ids"] = peers.ids
                row["undoKey"] = "undo:" + str(min(peers.statement_id.ids))
        accounts = [j.default_account_id.id for j in journals]
        lines = svc.env["account.move.line"].search([
            ("parent_state", "=", "posted"), ("company_id", "=", svc.env.company.id),
            ("account_id", "in", accounts)], order="date desc,id desc")
        transfers = svc.env["express.approval"].search([
            ("company_id", "=", svc.env.company.id), ("state", "=", "approved"),
            ("action", "=", "transfer")]).mapped("target")
        allocations = {}
        for i in items:
            if i.imported and i.statement_id:
                peers = members.get(i.statement_id.id)
                if peers:
                    books = peers.filtered("line_id")
                    if i.statement_id.id in adjustments:
                        if i.statement_id.move_id.id not in allocations:
                            portions = [(b.reference, b.cents, b.reference.split("#")[0] in transfers)
                                        for b in books] + adjustments[i.statement_id.id]
                            allocations.update(svc._adjusted_flows(peers.filtered("imported"), portions))
                        continue
                    if len(books) > 1 and len(peers.statement_id) > 1:
                        # Use actual partial reconciliation amounts on each bank date.
                        counter = i.statement_id.move_id.line_ids.filtered(
                            lambda l: l.account_id == books.line_id.account_id)
                        portions = []
                        for link in counter.matched_debit_ids | counter.matched_credit_ids:
                            other = link.credit_move_id if link.debit_move_id == counter else link.debit_move_id
                            book = books.filtered(lambda b: b.line_id == other)
                            if not book and other.move_id in svc._bank_offsets(i.statement_id).move_id:
                                continue
                            book.ensure_one()
                            amount = round(link.amount * 100) * (1 if i.cents > 0 else -1)
                            portions.append((book.reference, amount, book.reference.split("#")[0] in transfers))
                        if sum(p[1] for p in portions) != i.cents:
                            raise UserError("ตรวจสอบยอดกระทบยอดรายวัน")
                        allocations[i.statement_id.move_id.id] = portions
                        continue
                    allocations[i.statement_id.move_id.id] = (
                        [(b.reference, b.cents, b.reference.split("#")[0] in transfers) for b in books]
                        if len(books) > 1 else [(i.reference, i.cents, books.reference.split("#")[0] in transfers)])
            elif i.statement_id and i.statement_id.id not in members:
                allocations[i.statement_id.move_id.id] = [(i.reference, i.cents, i.reference.split("#")[0] in transfers)]
        data["flows"] = []
        for line in lines:
            move = line.move_id
            if move.id in reversed_moves:
                continue
            code = next(j.code for j in journals if j.default_account_id == line.account_id)
            parts = allocations.get(move.id)
            if not parts:
                internal = len(move.line_ids.filtered(lambda x: x.account_id.id in accounts)) > 1
                parts = [(move.ref or line.name, round(line.balance * 100), internal)]
            for index, (ref, amount, internal) in enumerate(parts):
                data["flows"].append(dict(id=f"{line.id}-{index}", day=line.date, ref=ref,
                                          bank=code, internal=internal, amount=amount / 100))
        return data

    @api.model
    def desktop_bank_preview(self, bank, filename, encoded, profile=None):
        if self.env.cr.dbname not in LAB or "maker" not in self._roles():
            raise AccessError("Cash lab requester required")
        rows = parse_file(filename, encoded, profile)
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
        if self.env.cr.dbname in (P21, P22, P23, P24, P25, P26, P27, P28, P29, P30, P31, P33):
            history = self.env["express.approval"].search([
                ("company_id", "=", self.env.company.id), ("state", "=", "approved"),
                ("action", "=", "statement")])
            existing.update(r["ref"] for req in history if req.payload["bank"] == bank
                            for r in req.payload["rows"])
        for row in rows:
            self._cash_date(row["day"])
            ref = row["ref"]
            if not re.fullmatch(r"[A-Za-z0-9ก-๙ ._/-]{1,100}", ref) or not ref.strip() or ref in existing or ref in seen:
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

    def _review_bank(self, action, target, v, execute=False):
        if self.env.cr.dbname not in (P21, P22, P23, P24, P25, P26, P27, P28, P29, P30, P31, P33):
            raise AccessError("Phase 21 only")
        items = self._cash_items().filtered(lambda i: not i.statement_id)
        item = items.filtered(lambda i: i.imported and target == f"bank:{i.id}")
        if len(item) != 1:
            raise UserError("รายการนี้ถูกกระทบยอดแล้วหรือไม่พบรายการ")
        self._cash_date(str(item.day))
        bank = item.journal_id.code
        old = f"{bank} · {item.day} · {item.reference} · {item.cents / 100:,.2f}"
        if action == "pair":
            peer = items.filtered(lambda i: not i.imported and i.id == v.get("peer")
                                  and i.journal_id == item.journal_id and i.cents == item.cents)
            if len(peer) != 1:
                raise UserError("ตรวจบัญชี ยอดเงิน และสถานะอีกครั้ง")
            self._cash_date(str(peer.day))
            if execute:
                self._settle(item, item | peer)
            return f"{old} ↔ {peer.day} · {peer.reference} · {peer.cents / 100:,.2f}"
        ref = v["ref"].strip()
        day = self._cash_date(v["day"])
        amount = cents(v["amount"])
        if ref != item.reference:
            self._batch(bank, [dict(day=v["day"], ref=ref, amount=v["amount"])])
        if (day, ref, amount) == (item.day, item.reference, item.cents):
            raise UserError("ยังไม่ได้แก้ไขข้อมูล")
        if execute:
            item.write(dict(reference=ref, day=day, cents=amount))
            self._match_item(item)
        return f"{old} → {day} · {ref} · {amount / 100:,.2f}"

    def _describe(self, action, target, values):
        if action in ("adjustment", "undo_adjustment", "reduce_adjustment"):
            return self._difference_request(action, target, values)
        if action in ("split_open", "undo_amount"):
            return self._amount_request(action, target, values)
        if action in ("group", "unmatch", "partial_undo"):
            return self._bank_group(action, target, values)
        if action in ("pair", "correct"):
            return self._review_bank(action, target, values)
        if action not in ACTIONS or self.env.cr.dbname not in LAB:
            return super()._describe(action, target, values)
        bank = values.get("bank")
        if action == "statement":
            source = values.get("source", "Auto")
            if source not in ("Auto", "SCB", "KBANK", "BBL", "KTB", "BAY", "TTB", "GSB", "BAAC", "CIMBT", "UOB", "KKP", "Other"):
                raise UserError("Unknown statement source")
            rows = values["rows"]
            self._batch(bank, rows)
            total = sum(cents(r["amount"]) for r in rows)
            return ("" if source == "Auto" else source + " · ") + f"{bank} · {len(rows)} rows · {total / 100:,.2f} THB"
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
        self._settle(item, pair)

    def _settle(self, item, pair):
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
        if op in ("adjustment", "undo_adjustment", "reduce_adjustment"):
            return self._difference_request(op, req.target, v, execute=True)
        if op in ("split_open", "undo_amount"):
            return self._amount_request(op, req.target, v, execute=True)
        if op in ("group", "unmatch", "partial_undo"):
            return self._bank_group(op, req.target, v, execute=True)
        if op in ("pair", "correct"):
            return self._review_bank(op, req.target, v, execute=True)
        if op not in ACTIONS or self.env.cr.dbname not in LAB:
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
