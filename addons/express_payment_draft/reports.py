import math

from odoo import api, fields, models, Command, _
from odoo.exceptions import AccessError, UserError


class Reports(models.AbstractModel):
    _inherit = "express.bridge"

    def _tax_lab(self):
        return self.env.cr.dbname in ("express_bridge_lab_p16", "express_bridge_lab_p17", "express_bridge_lab_p18", "express_bridge_lab_p19", "express_bridge_lab_p20", "express_bridge_lab_p21", "express_bridge_lab_p22", "express_bridge_lab_p23", "express_bridge_lab_p24", "express_bridge_lab_p25", "express_bridge_lab_p26", "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33") and self._posting_access()

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if not self._tax_lab():
            return data
        lines = self.env["account.move.line"].search([
            ("company_id", "=", self.env.company.id), ("parent_state", "=", "posted"),
            ("account_id", "!=", False)], order="date, move_id, id")
        data["entries"] = [dict(id=l.id, date=l.date, number=l.move_id.name,
                                journal=l.journal_id.code, code=l.account_id.code,
                                name=l.account_id.name, ref=l.move_id.ref or l.name or "",
                                debit=round(l.debit * 100), credit=round(l.credit * 100))
                           for l in lines]
        refs = set(lines.move_id.mapped("ref"))
        for row in data["ledger"]:
            row["withhold"] = bool(row["balance"] and "WHT " + row["number"] not in refs)
        return data

    @api.model
    def desktop_withhold(self, key, version, amount):
        if not self._tax_lab():
            raise AccessError(_("Phase 16 accounting access required."))
        service = self.with_context({}, allowed_company_ids=self.env.company.ids, tracking_disable=True)
        env = service.env
        env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [env.company.id])
        docs, _payments = service._posting_records()
        doc = docs.filtered(lambda m: key == "m" + str(m.id))
        if not doc or doc.state != "posted" or doc.write_date.isoformat() != version:
            raise UserError(_("Refresh the posted bill."))
        currency = doc.currency_id
        if (type(amount) not in (int, float) or not math.isfinite(amount)
                or amount <= 0 or amount > doc.amount_residual or round(amount, 2) != amount):
            raise UserError(_("Enter a positive THB amount within the open balance."))
        scope = [("company_id", "=", env.company.id)]
        ref = "WHT " + doc.name
        if env["account.move"].search_count(scope + [("ref", "=", ref)]):
            raise UserError(_("Withholding already recorded for this bill."))
        sale = doc.move_type == "out_invoice"
        kind = "asset_receivable" if sale else "liability_payable"
        line = doc.line_ids.filtered(lambda l: l.account_id.account_type == kind and not l.reconciled)
        line.ensure_one()
        account = env["account.account"].search([
            ("company_ids", "in", env.company.ids), ("code", "=", "131100" if sale else "251100")])
        journal = env["account.journal"].search(scope + [("code", "=", "MISC")])
        if len(account) != 1 or len(journal) != 1:
            raise UserError(_("Check withholding accounts and journal."))
        if self._phase18():
            self._check_open(fields.Date.today())
        before = doc.amount_residual
        value = amount if sale else -amount
        entry = env["account.move"].create(dict(
            journal_id=journal.id, date=fields.Date.today(), ref=ref,
            line_ids=[Command.create(dict(account_id=a.id, partner_id=doc.partner_id.id, name=ref,
                                          debit=max(v, 0), credit=max(-v, 0)))
                      for a, v in [(account, value), (line.account_id, -value)]]))
        entry.action_post()
        counterpart = entry.line_ids.filtered(lambda l: l.account_id == line.account_id)
        (line + counterpart).reconcile()
        if (entry.state != "posted" or not counterpart.reconciled
                or currency.compare_amounts(doc.amount_residual, before - amount)):
            raise UserError(_("Withholding reconciliation failed."))
        return entry.name
