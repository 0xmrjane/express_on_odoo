import csv


def ledger():
    env.flush_all()
    env.cr.execute("SELECT id, state, amount_total, write_date FROM account_move ORDER BY id")
    return env.cr.fetchall()


before = ledger()
if len(before) != 17 or any(r[1] != "draft" for r in before):
    raise RuntimeError("Expected Phase 4 lab")
bridge = env["express.bridge"]
result = bridge._opening_stock()
moves = env["stock.move"].search([]).ids
if bridge._opening_stock() != result or env["stock.move"].search([]).ids != moves or ledger() != before:
    raise RuntimeError("Repeat or ledger mismatch")
env.cr.commit()
with open("stock_check.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.writer(f)
    writer.writerow("warehouse sku express_qty odoo_qty express_value odoo_value express_unitpr implied_location_cost odoo_company_cost".split())
    writer.writerows(result)
print("PASS", len(result), len(moves))
