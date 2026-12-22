from collections import defaultdict
from math import isfinite

from odoo import Command, api, fields, models, _
from odoo.exceptions import AccessError, UserError
from odoo.tools.float_utils import float_round


class DesktopCredits(models.AbstractModel):
    _inherit = "express.bridge"

    @api.model
    def desktop_credit(self, doc_id, version, items, reason):
        """Return only the selected quantities and create the linked draft in one transaction."""
        env = self.env
        if (env.cr.dbname not in ("express_bridge_lab", "express_bridge_lab_p8",
                                  "express_bridge_lab_p9", "express_bridge_lab_p10")
                or env.company.currency_id.name != "THB"
                or not all(env.user.has_group(g) for g in (
                    "base.group_system", "account.group_account_invoice", "stock.group_stock_user"))):
            raise AccessError("Lab inventory and billing access required")
        if (not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 200
                or not isinstance(items, list) or not 1 <= len(items) <= 100):
            raise UserError(_("Select product quantities and enter a reason."))
        env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [env.company.id])
        model = env["account.move"]
        doc = model.search([
            ("id", "=", doc_id), ("company_id", "=", env.company.id),
            ("currency_id", "=", env.company.currency_id.id), ("state", "=", "draft"),
            ("move_type", "in", ["out_invoice", "in_invoice"]), ("express_desktop_entry", "=", True),
            ("express_return_id", "=", False), ("express_stock_picking_id", "!=", False)])
        if not doc:
            raise UserError(_("Select an outstanding Desktop shipment."))
        doc.check_access("write")
        env.cr.execute("SELECT id FROM account_move WHERE id=%s FOR UPDATE", [doc.id])
        if doc.posted_before or doc.payment_ids or doc.write_date.isoformat() != version:
            raise UserError(_("Draft changed. Refresh and review the remaining quantities."))
        credits = model.search([("reversed_entry_id", "=", doc.id)])
        kind = "out_refund" if doc.move_type == "out_invoice" else "in_refund"
        if (len(credits) != doc.express_credit_count
                or any(c.state != "draft" or c.move_type != kind or c.partner_id != doc.partner_id
                       or c.express_return_id.state != "done" for c in credits)):
            raise UserError(_("Review the existing credits and stock returns."))
        lines = {line.id: line for line in doc.invoice_line_ids}
        used = defaultdict(float)
        credited = defaultdict(float)
        for previous in credits.invoice_line_ids:
            source = previous.express_source_line_id
            if (source.id not in lines or previous.product_id != source.product_id
                    or previous.quantity <= 0 or previous.price_unit != source.price_unit
                    or previous.discount != source.discount or previous.tax_ids != source.tax_ids):
                raise UserError(_("A previous credit line changed."))
            used[source.id] = round(used[source.id] + previous.quantity, 2)
            credited[source.id] += previous.price_total
        selected = defaultdict(float)
        seen = set()
        commands = []
        expected_base = expected_tax = 0
        money = doc.currency_id.round
        for item in items:
            key, qty = item.get("id"), item.get("qty")
            if (type(key) is not int or key not in lines or key in seen
                    or type(qty) not in (float, int) or not isfinite(qty) or qty <= 0):
                raise UserError(_("Invalid line or quantity."))
            seen.add(key)
            line = lines[key]
            tax = line.tax_ids
            if (qty > round(line.quantity - used[key], 2)
                    or float_round(qty, precision_rounding=line.product_uom_id.rounding) != qty
                    or qty != round(qty, 2) or len(tax) != 1 or tax.price_include
                    or tax.amount_type != "percent" or tax.amount != 7
                    or line.product_uom_id != line.product_id.uom_id):
                raise UserError(_("Check the remaining quantity, unit and 7% tax."))
            base = money(line.price_unit * qty * (1 - line.discount / 100))
            vat = money(base * tax.amount / 100)
            total = money(credited[key] + base + vat)
            if (total > money(line.price_total)
                    or (round(qty + used[key], 2) == line.quantity and total != money(line.price_total))):
                raise UserError(_("Rounding difference. Review the quantity before returning stock."))
            expected_base += base
            expected_tax += vat
            selected[line.product_id] = round(selected[line.product_id] + qty, 2)
            commands.append(Command.create(dict(
                express_source_line_id=key, product_id=line.product_id.id, name=line.name,
                product_uom_id=line.product_uom_id.id, quantity=qty, price_unit=line.price_unit,
                discount=line.discount, tax_ids=[Command.set(tax.ids)], account_id=line.account_id.id)))
        with env.cr.savepoint():
            reverse, adjustment = self._reverse_stock(
                doc, doc.express_stock_picking_id, reason.strip(), selected, credits.express_return_id)
            number = len(credits) + 1
            credit = model.with_context(tracking_disable=True).create(dict(
                move_type=kind, reversed_entry_id=doc.id, partner_id=doc.partner_id.id,
                currency_id=doc.currency_id.id, journal_id=doc.journal_id.id,
                invoice_date=fields.Date.context_today(self), invoice_origin=doc.ref,
                ref=f"CN-{doc.id}-{number:02}", express_return_id=reverse.id,
                express_return_adjustment=adjustment, express_return_reason=reason.strip(),
                invoice_line_ids=commands))
            if (credit.state != "draft" or doc.state != "draft"
                    or money(credit.amount_untaxed) != money(expected_base)
                    or money(credit.amount_tax) != money(expected_tax)
                    or money(credit.amount_total) != money(expected_base + expected_tax)
                    or money(sum(credits.mapped("amount_total")) + credit.amount_total) > money(doc.amount_total)):
                raise UserError(_("Credit totals differ. Stock and credit rolled back."))
            doc.express_credit_count = number
        return credit.id
