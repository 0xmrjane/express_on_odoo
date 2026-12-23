"""One-time migration for the isolated Phase 15 fixture. Run in Odoo shell."""
from odoo import Command, fields


def setup_tax_lab(env):
    if env.cr.dbname != "express_bridge_lab_p16":
        raise ValueError("Phase 16 copy required")
    company = env.company
    moves = env["account.move"].with_context(tracking_disable=True)
    scope = [("company_id", "=", company.id)]
    posted = moves.search(scope + [("state", "=", "posted")])
    if len(posted) != 4 or company.currency_id.name != "THB":
        raise ValueError("Expected the original four Phase 15 entries")
    for code, name, kind in [
        ("131100", "WHT receivable", "asset_current"),
        ("251100", "WHT payable", "liability_current"),
    ]:
        env["account.account"].create(dict(code=code, name=name, account_type=kind,
                                           company_ids=[Command.set(company.ids)]))
    journal = env["account.journal"].search(scope + [("code", "=", "MISC")])
    journal.ensure_one()
    for side, code, expected in [("sale", "251000", -1680), ("purchase", "131000", 476)]:
        tax = env["account.tax"].with_context(lang="en_US").search(
            scope + [("name", "=", "Express Lab 7% " + side), ("type_tax_use", "=", side)])
        tax.ensure_one()
        account = env["account.account"].search([("company_ids", "in", company.ids), ("code", "=", code)])
        account.ensure_one()
        rules = tax.invoice_repartition_line_ids | tax.refund_repartition_line_ids
        rules.filtered(lambda r: r.repartition_type == "tax").write({"account_id": account.id})
        drafts = env["account.move.line"].search(scope + [
            ("parent_state", "=", "draft"), ("tax_line_id", "=", tax.id)])
        drafts.write({"account_id": account.id})
        line = posted.line_ids.filtered(lambda l: l.tax_line_id == tax)
        line.ensure_one()
        if line.balance != expected or line.account_id == account:
            raise ValueError("Unexpected legacy VAT balance")
        adjustment = moves.create(dict(
            journal_id=journal.id, date=fields.Date.today(), ref="VAT adjustment " + line.move_id.name,
            line_ids=[Command.create(dict(account_id=a.id, partner_id=line.partner_id.id,
                                          name=line.name, debit=max(v, 0), credit=max(-v, 0)))
                      for a, v in [(line.account_id, -expected), (account, expected)]]))
        adjustment.action_post()
        print(side, adjustment.name, len(drafts), account.code, expected)
