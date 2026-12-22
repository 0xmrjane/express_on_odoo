import csv
from odoo.exceptions import UserError
from collections import Counter

if env.cr.dbname != "express_bridge_lab":
    raise RuntimeError("Lab only")
thb = env.ref("base.THB")
if env.company.currency_id != thb:
    if env["account.move"].search_count([]):
        raise RuntimeError("Only change currency in an empty lab")
    thb.active = True
    env.company.currency_id = thb
for use in ("sale", "purchase"):
    name = "Express Lab 7% " + use
    if not env["account.tax"].search_count([("name", "=", name), ("company_id", "=", env.company.id)]):
        env["account.tax"].create(dict(name=name, type_tax_use=use, amount_type="percent", amount=7))
bridge = env["express.bridge"]
first = bridge._sync_drafts()
env.flush_all()
env.invalidate_all()
second = bridge._sync_drafts()
assert Counter(r[1] for r in first) == {"out_invoice": 10, "in_invoice": 7}
assert second == [r[:4] + [False] + r[5:] for r in first]
assert env["account.move"].search_count([]) == 17
assert not env["account.move"].search_count([("state", "!=", "draft")])
# Simulate a reviewer editing a price, then undo the test change.
class UndoReview(Exception):
    pass


try:
    with env.cr.savepoint():
        line = env["account.move"].browse(first[0][2]).invoice_line_ids[0]
        line.price_unit += 1
        try:
            bridge._sync_drafts()
        except UserError as exc:
            if "Line mismatch: " + first[0][0] not in str(exc):
                raise
            raise UndoReview()
        raise RuntimeError("Edited draft went unnoticed")
except UndoReview:
    pass
assert bridge._sync_drafts() == second
env.cr.commit()
with open("draft_check.csv", "w", newline="", encoding="utf-8-sig") as f:
    writer = csv.writer(f)
    writer.writerow("ref type id state created lines express_base express_tax express_total odoo_base odoo_tax odoo_total".split())
    writer.writerows(first)
print("PASS", len(first), "drafts, created", sum(r[4] for r in first))
