from collections import defaultdict

from odoo import api, models, _
from odoo.exceptions import AccessError, UserError


class DesktopReturns(models.AbstractModel):
    _inherit = "express.bridge"

    @api.model
    def desktop_reverse(self, doc_id, version, action, reason):
        env = self.env
        if (env.cr.dbname not in ("express_bridge_lab", "express_bridge_lab_p8", "express_bridge_lab_p9", "express_bridge_lab_p10")
                or env.company.currency_id.name != "THB"
                or not all(env.user.has_group(g) for g in (
                    "base.group_system", "account.group_account_invoice", "stock.group_stock_user"))):
            raise AccessError("Lab inventory and billing access required")
        if action not in ("return", "cancel") or not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 200:
            raise UserError(_("Enter a reason (1–200 characters)."))
        env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [env.company.id])
        doc = env["account.move"].search([
            ("id", "=", doc_id), ("company_id", "=", env.company.id),
            ("currency_id", "=", env.company.currency_id.id), ("state", "=", "draft"),
            ("move_type", "in", ["out_invoice", "in_invoice"]), ("express_desktop_entry", "=", True)])
        if not doc:
            raise UserError(_("Only local Desktop drafts can be reversed."))
        doc.check_access("write")
        env.cr.execute("SELECT id FROM account_move WHERE id=%s FOR UPDATE", [doc.id])
        if doc.posted_before or doc.payment_ids or doc.write_date.isoformat() != version:
            raise UserError(_("Document changed or linked to a payment. Refresh and review."))
        if doc.express_credit_count:
            raise UserError(_("Use the credit note workflow for remaining quantities."))
        original = doc.express_stock_picking_id
        if action == "return" and (not original or doc.express_return_id):
            raise UserError(_("No outstanding transfer to return."))
        with env.cr.savepoint():
            if original and not doc.express_return_id:
                self._reverse_stock(doc, original, reason.strip())
            if action == "cancel":
                if doc.express_return_id and doc.express_return_id.state != "done":
                    raise UserError(_("Incomplete stock return."))
                doc.with_context(tracking_disable=True).button_cancel()
                doc.express_cancel_reason = reason.strip()
        return doc.state

    def _reverse_stock(self, doc, original, reason, selection=None, prior=None):
        env = self.env
        company = env.company
        sale = doc.move_type == "out_invoice"
        wh = original.picking_type_id.warehouse_id
        stock = wh.lot_stock_id
        moves = original.move_ids
        partial = selection is not None
        prior = prior or env["stock.picking"]
        existing = env["stock.picking"].search([("return_id", "=", original.id), ("state", "!=", "cancel")])
        if (original.company_id != company or original.state != "done" or not moves
                or wh.code not in ("EX01", "EX02") or company.stock_move_email_validation
                or original.picking_type_id.code != ("outgoing" if sale else "incoming")
                or original.partner_id != doc.partner_id or original.origin != doc.ref
                or set(existing.ids) != set(prior.ids)):
            raise UserError(_("Check the original transfer and any existing returns."))
        demand = defaultdict(float)
        remaining = dict(selection or {})
        allocation = {}
        values = defaultdict(float)
        for move in moves:
            p = move.product_id
            if (p.company_id != company or p.tracking != "none" or p.valuation != "manual_periodic"
                    or p.cost_method != "average" or move.state != "done" or move.quantity <= 0
                    or move.product_uom != p.uom_id or not move.stock_valuation_layer_ids
                    or move.returned_move_ids.filtered(lambda m: m.state != "cancel" and m.picking_id not in prior)
                    or (move.location_id if sale else move.location_dest_id) != stock):
                raise UserError(_("Unsupported stock move or a prior return exists."))
            used = sum(move.returned_move_ids.filtered(lambda m: m.state == "done").mapped("quantity"))
            qty = min(round(move.quantity - used, 2), remaining.get(p, 0)) if partial else move.quantity
            if qty < 0:
                raise UserError(_("Invalid prior return quantity."))
            if not qty:
                continue
            allocation[move.id] = qty
            if partial:
                remaining[p] = round(remaining[p] - qty, 2)
            demand[p] = round(demand[p] + qty, 2)
            # Round the cumulative value so the final slice absorbs any cent difference.
            amount = sum(move.stock_valuation_layer_ids.mapped("value"))
            rounded = company.currency_id.round
            values[p] += (rounded(amount * (used + qty) / move.quantity)
                          - rounded(amount * used / move.quantity))
        if not demand or any(remaining.values()):
            raise UserError(_("Return exceeds the outstanding stock quantity."))
        if not sale:
            for product, qty in demand.items():
                if env["stock.quant"]._get_available_quantity(product, stock) < qty:
                    raise UserError(_("Insufficient stock to return the full receipt."))
        before = {p: (p.value_svl, p.with_context(location=stock.id).qty_available) for p in demand}
        wizard = env["stock.return.picking"].with_context(
            active_model="stock.picking", active_id=original.id, active_ids=original.ids,
            skip_sms=True, tracking_disable=True).create({"picking_id": original.id})
        for item in wizard.product_return_moves:
            item.quantity = allocation.get(item.move_id.id, 0)
        result = wizard.action_create_returns()
        reverse = env["stock.picking"].browse(result["res_id"])
        if (reverse.return_id != original or reverse.location_id != original.location_dest_id
                or reverse.location_dest_id != original.location_id or (not sale and reverse.state != "assigned")):
            raise UserError(_("Return must reverse the original locations in full."))
        for move in reverse.move_ids:
            move.quantity = move.product_uom_qty
            move.picked = True
        reverse.with_context(skip_sms=True, tracking_disable=True).button_validate()
        if reverse.state != "done" or reverse.move_ids.stock_valuation_layer_ids.account_move_id:
            raise UserError(_("Stock return was not completed under manual valuation."))
        actual = defaultdict(float)
        for move in reverse.move_ids:
            actual[move.product_id] = round(actual[move.product_id] + move.quantity, 2)
        if actual != demand:
            raise UserError(_("Returned products differ from the request."))
        adjustment = 0
        for p, qty in demand.items():
            old_value, old_qty = before[p]
            original_value = values[p]
            expected = company.currency_id.round(old_value - original_value)
            # AVCO supplier returns consume current average cost. Restore the original
            # transaction value with a separate, traceable manual revaluation.
            delta = company.currency_id.round(expected - p.value_svl)
            if delta:
                if (sale and not partial) or p.quantity_svl <= 0 or expected < 0:
                    raise UserError(_("Review valuation before reversing this transfer."))
                env["stock.valuation.layer.revaluation"].create({
                    "product_id": p.id, "added_value": delta,
                    "reason": f"{original.name} / {reverse.name} / {doc.ref}",
                }).action_validate_revaluation()
                adjustment += delta
            if (company.currency_id.compare_amounts(p.value_svl, expected)
                    or round(p.with_context(location=stock.id).qty_available - old_qty, 2) != (qty if sale else -qty)):
                raise UserError(_("Return quantity or valuation mismatch."))
            # Odoo rounds layer amounts to cents. Recompute from those actual values
            # so a complete reversal does not accumulate fractional average-cost drift.
            if p.quantity_svl > 0:
                p.with_context(disable_auto_svl=True).standard_price = p.value_svl / p.quantity_svl
        if partial:
            return reverse, adjustment
        doc.write({"express_return_id": reverse.id, "express_return_reason": reason,
                   "express_return_adjustment": adjustment})
