"""Create dedicated interest accounts only in the isolated bank lab."""
from odoo import Command


def setup(env):
    if env.cr.dbname != "express_bridge_lab_p25" or env.company.currency_id.name != "THB":
        raise ValueError("Wrong database or currency")
    accounts = env["account.account"]
    for code, name, kind in [("451000", "Interest Income", "income_other"),
                             ("621000", "Interest Expense", "expense")]:
        if not accounts.search_count([("company_ids", "in", env.company.ids), ("code", "=", code)]):
            accounts.create(dict(code=code, name=name, account_type=kind,
                                 company_ids=[Command.set(env.company.ids)]))
        env["express.bridge"]._adjustment_account(code, kind)
    env["express.bridge"]._adjustment_account("620000", "expense")
