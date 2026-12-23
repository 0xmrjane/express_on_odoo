"""Extra Odoo shell checks after verify_amounts.py, rolled back including approvals."""
from odoo.exceptions import AccessError, UserError


def verify(env):
    if env.cr.dbname != "express_bridge_lab_p24":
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

    def args(rows, amount):
        bank = rows.filtered("imported")[0]
        book = rows.filtered("line_id")[0]
        return ("undo_amount", f"undo:{min(rows.statement_id.ids)}",
                dict(row=bank.id, book=book.id, amount=amount, ids=rows.ids))

    def reverse(rows):
        svc._bank_group("unmatch", f"undo:{min(rows.statement_id.ids)}", {"ids": rows.ids}, execute=True)
        assert not rows.statement_id

    def balance():
        data = maker.desktop_data()
        flow = sum(round(l["amount"] * 100) for l in data["flows"])
        assert flow == sum(round(j["balance"] * 100) for j in data["cashbook"])
        return flow

    start = balance()
    pair = svc._cash_items().filtered(lambda i: i.reference == "P20")
    assert pair.mapped("cents") == [-70000, -70000]
    for n in ("0", "-1", "700", "701", "0.001", "NaN"):
        reject(svc._describe, *args(pair, n))
    a = args(pair, "0.01")
    reject(reader.desktop_request, *a, "reader")
    req = maker.desktop_request(*a, "one satang")
    reject(maker.desktop_decide, req, True, "self")
    reject(maker.desktop_request, *a, "duplicate")
    checker.desktop_decide(req, True, "approve")
    assert balance() == start + 1
    assert pair.mapped("cents") == [-69999, -69999]
    reverse(pair)
    reject(svc._describe, *a)
    assert balance() == start + 70000
    split = svc._cash_items().filtered(lambda i: i.reference.startswith("P20#") and i.statement_id)
    assert len(split) == 4
    svc._amount_request(*args(split, "20.25"), execute=True)
    assert balance() == start + 72025
    reverse(split)
    assert balance() == start + 100000
    receipt = svc._cash_items().filtered(lambda i: i.reference == "R20")
    svc._amount_request(*args(receipt, "300"), execute=True)
    assert balance() == start + 70000
    print("Invalid amounts, roles, duplicate, satang, full undo, group, receipt and cash flow OK")
