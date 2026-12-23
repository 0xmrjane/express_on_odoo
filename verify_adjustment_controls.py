"""Run from a clean lab shell after the browser checks. Rolls back its changes."""
from odoo.exceptions import AccessError, UserError


def verify(env):
    if env.cr.dbname != "express_bridge_lab_p25":
        raise ValueError("Wrong lab")
    try:
        _verify(env)
    finally:
        env.cr.rollback()


def _verify(env):
    maker, checker, reader = [env["express.bridge"].with_user(
        env["res.users"].search([("login", "=", "lab19_" + role)]))
        for role in ("maker", "checker", "reader")]
    svc = maker._service()

    def reject(fn, *args):
        try:
            fn(*args)
        except (AccessError, UserError):
            return
        raise AssertionError("Unexpected acceptance")

    def total():
        data = maker.desktop_data()
        balance = sum(round(r["balance"] * 100) for r in data["cashbook"])
        assert balance == sum(round(r["amount"] * 100) for r in data["flows"])
        return balance

    start = total()
    bank = svc.env["express.cash.item"].create(dict(
        journal_id=svc._journal("BNK1").id, reference="FEE-CONTROL", day="2026-12-23",
        cents=-125, imported=True))
    target = f"bank:{bank.id}"
    for value in ("-1.25", "1.24", "1.26", "1.255", "0", "NaN"):
        reject(svc._describe, "adjustment", target, dict(ids=bank.ids, fee=value))
    reject(svc._describe, "adjustment", target, dict(ids=bank.ids, earned="1.25"))
    reject(svc._describe, "adjustment", target, dict(ids=bank.ids * 2, fee="1.25"))
    args = ("adjustment", target, dict(ids=bank.ids, fee="1.25"))
    reject(reader.desktop_request, *args, "reader")
    req = maker.desktop_request(*args, "fee check")
    reject(maker.desktop_decide, req, True, "self")
    reject(maker.desktop_request, *args, "duplicate")
    bank.cents = -126
    reject(checker.desktop_decide, req, True, "stale")
    bank.cents = -125
    checker.desktop_decide(req, True, "approved")
    assert total() == start - 125
    reject(svc._describe, *args)
    undo = ("undo_adjustment", f"undo:{bank.statement_id.id}", dict(ids=bank.ids))
    request = maker.desktop_request(*undo, "undo")
    checker.desktop_decide(request, True, "reverse")
    assert total() == start and not bank.statement_id
    reject(svc._describe, *undo)
    # Net deposit: combine two receipt clearing lines and withhold a bank fee.
    for ref in ("R20", "RQA20"):
        pair = svc._cash_items().filtered(lambda i: i.reference == ref)
        assert len(pair) == 2 and len(pair.statement_id) == 1
        svc._bank_group("unmatch", f"undo:{pair.statement_id.id}", {"ids":pair.ids}, execute=True)
    books = svc._cash_items().filtered(
        lambda i: not i.imported and i.reference in ("R20", "RQA20"))
    assert len(books) == 2 and books.journal_id == bank.journal_id
    bank.cents = sum(books.mapped("cents")) - 325
    combined = dict(ids=(books | bank).ids, fee="3.25")
    req = maker.desktop_request("adjustment", target, combined, "net deposit")
    checker.desktop_decide(req, True, "two payments")
    assert total() == start - 325 and all(l.reconciled for l in books.line_id)
    print("Net deposit with two receipts and fee OK")
    print("Invalid amounts, direction, role, duplicates, stale values, standalone posting and reversal OK")
