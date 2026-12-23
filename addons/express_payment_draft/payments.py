from collections import defaultdict
from uuid import UUID

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError


_REVISION = object()


class Revision(models.Model):
    _name = "express.payment.revision"
    _description = "Desktop voucher audit snapshot"
    _order = "id desc"

    payment_id = fields.Many2one("account.payment", required=True, index=True, ondelete="restrict")
    actor_id = fields.Many2one("res.users", required=True)
    reason = fields.Char(required=True)
    operation = fields.Selection([("edit", "Edit"), ("cancel", "Cancel")], required=True)
    before = fields.Json(required=True)
    after = fields.Json(required=True)


class Payment(models.Model):
    _inherit = "account.payment"

    express_request = fields.Char(copy=False, readonly=True, index=True)
    _sql_constraints = [("express_request_unique", "unique(express_request)", "Request already saved.")]

    def write(self, vals):
        protected = {"state", "amount", "payment_type", "partner_id", "partner_type", "journal_id",
                     "currency_id", "company_id", "date", "payment_method_line_id", "express_request",
                     "payment_reference", "memo", "move_id"}
        if (protected.intersection(vals) and self.filtered("express_request")
                and self.env.context.get("_desktop_revision") is not _REVISION):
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
        return (self.env.cr.dbname in ("express_bridge_lab_p13", "express_bridge_lab_p14")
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
        data["can_revise"] = self.env.cr.dbname == "express_bridge_lab_p14"
        payments = self.env["account.payment"].search([
            ("company_id", "=", self.env.company.id), ("express_request", "!=", False),
            ("state", "in", ["draft", "canceled"])], order="id desc")
        # Internal allocation records have no direct RPC access. Limit both ends
        # to documents already visible through the user's Odoo access rules.
        lines = self.env["express.payment.allocation"].sudo().search([
            ("payment_id", "in", payments.ids), ("invoice_id", "in", list(invoices))])
        by_payment = defaultdict(list)
        for line in lines:
            doc = invoices[line.invoice_id.id]
            if line.payment_id.state == "draft":
                doc["reserved"] = round(doc.get("reserved", 0) + line.amount, 2)
            by_payment[line.payment_id.id].append(dict(id=doc["id"], code=doc["code"], amount=line.amount))
        history = defaultdict(list)
        if data["can_revise"]:
            events = self.env["express.payment.revision"].sudo().search([
                ("payment_id", "in", list(by_payment))])
            for event in events:
                history[event.payment_id.id].append(dict(
                    id=event.id, actor=event.actor_id.name, reason=event.reason,
                    operation=event.operation, time=fields.Datetime.context_timestamp(
                        self, event.create_date).isoformat(timespec="seconds"),
                    before=event.before, after=event.after))
        data["vouchers"] = [dict(
            state=p.state, method=p.payment_method_line_id.id, partner=p.partner_id.id,
            history=history[p.id], version=history[p.id][0]["id"] if history[p.id] else 0,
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
        amounts, partner = self._validate_parts(data, incoming, allocations, {})
        total = sum(amounts.values()) / 100
        with env.cr.savepoint():
            payment = model.with_context({}, tracking_disable=True, allowed_company_ids=[env.company.id]).create({
                "payment_type": direction, "partner_type": "customer" if incoming else "supplier",
                "partner_id": partner, "date": date, "memo": memo.strip(),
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

    def _validate_parts(self, data, incoming, allocations, released):
        docs = {d["id"]: d for d in data["sales" if incoming else "bills"]}
        credits = defaultdict(int)
        for credit in data["credits"]:
            credits[credit["source_id"]] += round(credit["amount"] * 100)
        amounts = {}
        partners = set()
        for item in allocations:
            if not isinstance(item, dict):
                raise UserError(_("Invalid allocation."))
            key, cents = item.get("id"), item.get("cents")
            if (type(key) is not int or key not in docs or key in amounts
                    or type(cents) is not int or cents <= 0):
                raise UserError(_("Invalid bill or amount."))
            doc = docs[key]
            available = round(doc["amount"] * 100) - credits[key] - round(doc.get("reserved", 0) * 100)
            available += released.get(key, 0)
            if cents > available or item.get("available") != available or item.get("version") != doc["version"]:
                raise UserError(_("Balance changed or exceeded. Refresh the workspace."))
            partners.add(doc["partner"])
            amounts[key] = cents
        if len(partners) != 1 or not all(partners):
            raise UserError(_("Select bills for one partner only."))
        return amounts, partners.pop()

    def _payment_snapshot(self, payment, parts):
        return dict(date=str(payment.date), journal=payment.journal_id.name,
                    note=payment.memo or "", amount=payment.amount, state=payment.state,
                    lines=[dict(id=a.invoice_id.id, code=a.invoice_id.ref, amount=a.amount)
                           for a in parts.sorted(lambda a: a.invoice_id.id)] if payment.state == "draft" else [])

    @api.model
    def desktop_revise_payment(self, payment_id, version, operation, reason, changes):
        env = self.env
        if not self._draft_access() or env.cr.dbname != "express_bridge_lab_p14":
            raise AccessError("Phase 14 lab and billing access required")
        if (operation not in ("edit", "cancel") or not isinstance(reason, str)
                or not 1 <= len(reason.strip()) <= 200 or type(payment_id) is not int):
            raise UserError(_("Choose an action and enter a reason."))
        env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [env.company.id])
        payment = env["account.payment"].search([
            ("id", "=", payment_id), ("express_request", "!=", False),
            ("company_id", "=", env.company.id), ("currency_id", "=", env.company.currency_id.id),
            ("state", "=", "draft"), ("move_id", "=", False)])
        if not payment:
            raise UserError(_("Only active Desktop drafts without journal entries can change."))
        payment.check_access("write")
        env.cr.execute("SELECT id FROM account_payment WHERE id=%s FOR UPDATE", [payment.id])
        data = self.desktop_data()
        current = next((v for v in data["vouchers"] if v["id"] == payment.id), None)
        if not current or type(version) is not int or current["version"] != version:
            raise UserError(_("Payment changed. Refresh before continuing."))
        allocation = env["express.payment.allocation"].sudo()
        parts = allocation.search([("payment_id", "=", payment.id)])
        if len(parts) != len(current["allocations"]) or env.company.currency_id.compare_amounts(
                sum(parts.mapped("amount")), payment.amount):
            raise UserError(_("Review the original allocation records."))
        before = self._payment_snapshot(payment, parts)
        # Only this private in-process marker can pass the payment write guard.
        target = payment.with_context({}, allowed_company_ids=[env.company.id],
                                      tracking_disable=True, _desktop_revision=_REVISION)
        with env.cr.savepoint():
            if operation == "cancel":
                # Keep the old rows for history. Only active drafts reserve a balance.
                target.action_cancel()
            else:
                if not isinstance(changes, dict):
                    raise UserError(_("Invalid change."))
                rows = changes.get("allocations")
                note = changes.get("note")
                if (not isinstance(rows, list) or not 1 <= len(rows) <= 100
                        or not isinstance(note, str) or len(note) > 200):
                    raise UserError(_("Select bills and enter a valid note."))
                try:
                    day = fields.Date.to_date(changes.get("day"))
                except (ValueError, TypeError, AttributeError):
                    day = False
                method = self._manual_methods().filtered(
                    lambda m: m.id == changes.get("method")
                    and m.payment_method_id.payment_type == payment.payment_type)
                if not day or len(method) != 1:
                    raise UserError(_("Check the date and journal."))
                # Add back only this draft's allocation before testing the replacement.
                released = {a.invoice_id.id: round(a.amount * 100) for a in parts}
                amounts, partner = self._validate_parts(
                    data, payment.payment_type == "inbound", rows, released)
                if partner != payment.partner_id.id:
                    raise UserError(_("The partner cannot change."))
                target.write(dict(date=day, memo=note.strip(), amount=sum(amounts.values()) / 100,
                                  journal_id=method.journal_id.id, payment_method_line_id=method.id))
                parts.unlink()
                parts = allocation.create([dict(payment_id=payment.id, invoice_id=key,
                                                amount=value / 100) for key, value in amounts.items()])
                if (round(payment.amount * 100) != sum(amounts.values())
                        or payment.payment_method_line_id != method):
                    raise UserError(_("Saved amount or journal mismatch."))
            if payment.move_id or payment.state != ("draft" if operation == "edit" else "canceled"):
                raise UserError(_("Payment state verification failed."))
            after = self._payment_snapshot(payment, parts)
            if before == after:
                raise UserError(_("Nothing changed."))
            event = env["express.payment.revision"].sudo().create(dict(
                payment_id=payment.id, actor_id=env.uid, operation=operation,
                reason=reason.strip(), before=before, after=after))
        return event.id
