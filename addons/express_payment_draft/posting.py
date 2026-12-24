from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError

from .payments import _REVISION


class Posting(models.AbstractModel):
    _inherit = "express.bridge"

    def _posting_access(self):
        if self.env.cr.dbname in ("express_bridge_lab_p19", "express_bridge_lab_p20", "express_bridge_lab_p21", "express_bridge_lab_p22", "express_bridge_lab_p23", "express_bridge_lab_p24", "express_bridge_lab_p25", "express_bridge_lab_p26", "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33"):
            return self.env.su and self.env.company.currency_id.name == "THB"
        return (self.env.cr.dbname in ("express_bridge_lab_p15", "express_bridge_lab_p16", "express_bridge_lab_p17", "express_bridge_lab_p18")
                and self.env.company.currency_id.name == "THB"
                and self.env.user.has_group("base.group_system")
                and self.env.user.has_group("account.group_account_manager"))

    def _posting_records(self):
        company = self.env.company
        scope = [("company_id", "=", company.id), ("currency_id", "=", company.currency_id.id)]
        links = self.env["ir.model.data"].search([
            ("module", "=", "express_test"), ("model", "=", "account.move"),
            "|", ("name", "=like", "out_invoice_%"), ("name", "=like", "in_invoice_%")])
        docs = self.env["account.move"].search(scope + [
            ("move_type", "in", ["out_invoice", "in_invoice"]), ("state", "in", ["draft", "posted"]),
            "|", ("express_desktop_entry", "=", True), ("id", "in", links.mapped("res_id"))])
        payments = self.env["account.payment"].search(scope + [
            ("express_request", "!=", False), ("state", "in", ["draft", "paid", "in_process"])])
        return docs, payments

    def _parts(self, payment, docs):
        parts = self.env["express.payment.allocation"].sudo().search([("payment_id", "=", payment.id)])
        if not parts or not set(parts.invoice_id.ids).issubset(docs.ids):
            raise UserError(_("Missing or inaccessible bill."))
        return [(docs.browse(line.invoice_id.id), line.amount) for line in parts]

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if not self._posting_access():
            return data
        docs, payments = self._posting_records()
        rows = data["ledger"] = []
        for record in [*payments, *docs]:
            pay = record._name == "account.payment"
            move = record.move_id if pay else record
            parts = self._parts(record, docs) if pay else []
            date = record.date if pay else record.invoice_date
            posted = move.state == "posted"
            rows.append(dict(
                key=("p" if pay else "m") + str(record.id),
                version=record.write_date.isoformat(), code=record.payment_reference if pay else record.ref,
                name=record.partner_id.display_name, date=date, journal=record.journal_id.name,
                kind=record.payment_type if pay else record.move_type,
                amount=record.amount if pay else record.amount_total,
                number=move.name if posted else False, balance=move.amount_residual if posted and not pay else None,
                parts=[dict(code=m.ref, amount=a) for m, a in parts],
                blocked="date" if not date or date > fields.Date.context_today(self) else
                        "cash" if pay and record.journal_id.type != "cash" else
                        "bill" if any(m.state != "posted" for m, a in parts) else False))
        return data

    @api.model
    def desktop_post(self, key, version):
        if not self._posting_access():
            raise AccessError(_("Posting is restricted to the Phase 15 lab."))
        service = self.with_context({}, allowed_company_ids=[self.env.company.id],
                                    tracking_disable=True, mail_notify_force_send=False,
                                    _desktop_revision=_REVISION)
        self.env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [self.env.company.id])
        docs, payments = service._posting_records()
        pay = isinstance(key, str) and key.startswith("p")
        records = payments if pay else docs
        record = records.filtered(lambda r: key == ("p" if pay else "m") + str(r.id))
        if not record or record.state != "draft" or record.write_date.isoformat() != version:
            raise UserError(_("Draft changed or already posted. Refresh Desktop."))
        day = record.date if pay else record.invoice_date
        if day and service._phase18():
            service._check_open(min(day, record.date))
        if not day or day > fields.Date.context_today(service) or not record.partner_id:
            raise UserError(_("Check partner and document date."))
        if pay:
            move = service._post_cash(record, docs)
        else:
            if record.posted_before or record.amount_total <= 0 or record.express_credit_count:
                raise UserError(_("Only positive first-time invoices without returns are supported."))
            move = record
            move.action_post()
        lines = move.line_ids
        if (move.state != "posted" or not lines or not sum(lines.mapped("debit"))
                or not move.currency_id.is_zero(sum(lines.mapped("balance")))):
            raise UserError(_("Expected a balanced posted journal entry."))
        return move.name

    def _post_cash(self, payment, docs):
        parts = self._parts(payment, docs)
        currency = payment.currency_id
        journal = payment.journal_id
        incoming = payment.payment_type == "inbound"
        account = payment.destination_account_id
        if (payment.move_id or journal.type != "cash" or journal.company_id != self.env.company
                or journal.default_account_id.account_type != "asset_cash"
                or payment.payment_method_line_id not in self._manual_methods()
                or account.account_type != ("asset_receivable" if incoming else "liability_payable")
                or currency.compare_amounts(sum(a for m, a in parts), payment.amount)):
            raise UserError(_("Check manual cash journal, counterpart and allocations."))
        targets = []
        for doc, amount in parts:
            line = doc.line_ids.filtered(lambda l: l.account_id == account and not l.reconciled)
            if (doc.state != "posted" or doc.partner_id != payment.partner_id
                    or doc.move_type != ("out_invoice" if incoming else "in_invoice")
                    or len(line) != 1 or line.currency_id != currency
                    or currency.compare_amounts(amount, doc.amount_residual) > 0):
                raise UserError(_("Check posted bill, partner and open amount."))
            targets.append((line, amount, doc.amount_residual))
        # Manual cash settles directly in the cash journal, without bank clearing.
        payment.outstanding_account_id = journal.default_account_id
        payment.action_post()
        move = payment.move_id
        counter = move.line_ids.filtered(lambda l: l.account_id == account)
        if len(counter) != 1 or move.state != "posted":
            raise UserError(_("Missing payment journal entry."))
        for line, amount, before in targets:
            if currency.compare_amounts(amount, min(before, abs(counter.amount_residual))) == 0:
                (line + counter).reconcile()
            else:
                # Cap an intermediate partial match to its saved THB allocation.
                debit, credit = (line, counter) if incoming else (counter, line)
                self.env["account.partial.reconcile"].create(dict(
                    debit_move_id=debit.id, credit_move_id=credit.id, amount=amount,
                    debit_amount_currency=amount, credit_amount_currency=amount))
            if currency.compare_amounts(line.move_id.amount_residual, before - amount):
                raise UserError(_("Bill balance differs from its allocation."))
        if not counter.reconciled:
            raise UserError(_("Unmatched payment balance."))
        return move
