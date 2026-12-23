from collections import defaultdict
from uuid import UUID

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


class Payment(models.Model):
    _inherit = "account.payment"

    express_request = fields.Char(copy=False, readonly=True, index=True)
    _sql_constraints = [("express_request_unique", "unique(express_request)", "Request already saved.")]

    def write(self, vals):
        protected = {"state", "amount", "payment_type", "partner_id", "partner_type", "journal_id",
                     "currency_id", "company_id", "date", "payment_method_line_id", "express_request",
                     "payment_reference", "memo", "move_id"}
        if protected.intersection(vals) and self.filtered("express_request"):
            raise UserError(_("Desktop lab payments must remain unchanged in Draft."))
        return super().write(vals)


class Allocation(models.Model):
    _name = "express.payment.allocation"
    _description = "Desktop draft amount per invoice"
    _order = "payment_id desc, id"

    payment_id = fields.Many2one("account.payment", required=True, index=True, ondelete="restrict")
    invoice_id = fields.Many2one("account.move", required=True, index=True, ondelete="restrict")
    currency_id = fields.Many2one(related="payment_id.currency_id")
    amount = fields.Monetary(required=True)
    _sql_constraints = [
        ("one_per_bill", "unique(payment_id,invoice_id)", "Duplicate bill."),
        ("positive", "check(amount > 0)", "Enter a positive amount."),
    ]


class PaymentDesktop(models.AbstractModel):
    _inherit = "express.bridge"

    def _draft_access(self):
        return (self.env.cr.dbname == "express_bridge_lab_p13"
                and self.env.company.currency_id.name == "THB"
                and self.env.user.has_group("base.group_system")
                and self.env.user.has_group("account.group_account_invoice"))

    def _manual_methods(self):
        return self.env["account.payment.method.line"].search([
            ("journal_id.company_id", "=", self.env.company.id),
            ("journal_id.type", "in", ["cash", "bank"]), ("journal_id.active", "=", True),
            ("journal_id.currency_id", "in", [False, self.env.company.currency_id.id]),
            ("payment_method_id.code", "=", "manual")])

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if not self._draft_access():
            return data
        data["methods"] = [dict(id=m.id, direction=m.payment_method_id.payment_type,
                                name=m.journal_id.name) for m in self._manual_methods()]
        invoices = {r["id"]: r for k in ("sales", "bills") for r in data[k]}
        payments = self.env["account.payment"].search([
            ("company_id", "=", self.env.company.id), ("express_request", "!=", False),
            ("state", "=", "draft")], order="id desc")
        # Internal allocation records have no direct RPC access. Limit both ends
        # to documents already visible through the user's Odoo access rules.
        lines = self.env["express.payment.allocation"].sudo().search([
            ("payment_id", "in", payments.ids), ("invoice_id", "in", list(invoices))])
        by_payment = defaultdict(list)
        for line in lines:
            doc = invoices[line.invoice_id.id]
            doc["reserved"] = round(doc.get("reserved", 0) + line.amount, 2)
            by_payment[line.payment_id.id].append(dict(id=doc["id"], code=doc["code"], amount=line.amount))
        data["vouchers"] = [dict(
            id=p.id, code=p.payment_reference, date=p.date, name=p.partner_id.name,
            direction=p.payment_type, journal=p.journal_id.name, note=p.memo or "",
            author=p.create_uid.name, amount=p.amount, allocations=by_payment[p.id])
            for p in payments if p.id in by_payment]
        return data

    @api.model
    def desktop_payment(self, request, direction, method_id, day, memo, allocations):
        if not self._draft_access():
            raise AccessError("THB payment lab and billing access required")
        if direction not in ("inbound", "outbound") or not isinstance(memo, str) or len(memo) > 200:
            raise UserError(_("Invalid payment details."))
        try:
            token = str(UUID(str(request)))
            date = fields.Date.to_date(day)
        except (TypeError, ValueError, AttributeError):
            raise UserError(_("Invalid request or date."))
        if not date or not isinstance(allocations, list) or not 1 <= len(allocations) <= 100:
            raise UserError(_("Select a date and up to 100 bills."))
        env = self.env
        env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [env.company.id])
        model = env["account.payment"]
        existing = model.search([("express_request", "=", token), ("company_id", "=", env.company.id),
                                 ("create_uid", "=", env.uid)])
        if existing:
            return existing.id
        method = self._manual_methods().filtered(
            lambda m: m.id == method_id and m.payment_method_id.payment_type == direction)
        if len(method) != 1:
            raise UserError(_("Choose a manual cash or bank journal."))
        incoming = direction == "inbound"
        data = self.desktop_data()
        docs = {d["id"]: d for d in data["sales" if incoming else "bills"]}
        credits = defaultdict(int)
        for credit in data["credits"]:
            credits[credit["source_id"]] += round(credit["amount"] * 100)
        amounts = {}
        partners = set()
        for item in allocations:
            key, cents = item.get("id"), item.get("cents")
            if (type(key) is not int or key not in docs or key in amounts
                    or type(cents) is not int or cents <= 0):
                raise UserError(_("Invalid bill or amount."))
            doc = docs[key]
            available = round(doc["amount"] * 100) - credits[key] - round(doc.get("reserved", 0) * 100)
            if cents > available or item.get("available") != available or item.get("version") != doc["version"]:
                raise UserError(_("Balance changed or exceeded. Refresh the workspace."))
            partners.add(doc["partner"])
            amounts[key] = cents
        if len(partners) != 1 or not all(partners):
            raise UserError(_("Select bills for one partner only."))
        total = sum(amounts.values()) / 100
        with env.cr.savepoint():
            payment = model.with_context({}, tracking_disable=True, allowed_company_ids=[env.company.id]).create({
                "payment_type": direction, "partner_type": "customer" if incoming else "supplier",
                "partner_id": partners.pop(), "date": date, "memo": memo.strip(),
                "amount": total, "currency_id": env.company.currency_id.id,
                "journal_id": method.journal_id.id, "payment_method_line_id": method.id,
            })
            prefix = "RC" if incoming else "PV"
            payment.write({"express_request": token, "payment_reference": f"{prefix}-{payment.id:06}"})
            if (payment.state != "draft" or payment.move_id or payment.company_id != env.company
                    or payment.amount != total or payment.payment_type != direction):
                raise UserError(_("Expected a draft payment without a journal entry."))
            env["express.payment.allocation"].sudo().create([
                dict(payment_id=payment.id, invoice_id=key, amount=cents / 100)
                for key, cents in amounts.items()])
        return payment.id
