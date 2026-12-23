"""Check adjusted reversals in a fresh Odoo shell after the browser test."""
from odoo.exceptions import AccessError, UserError


def verify(env, prefix="QA26-"):
    if env.cr.dbname != "express_bridge_lab_p26":
        raise ValueError("Wrong lab")
    try:
        _verify(env, prefix)
    finally:
        env.cr.rollback()


def _verify(env, prefix):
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

    def balance():
        data = maker.desktop_data()
        cash = sum(round(r["balance"]*100) for r in data["cashbook"])
        assert cash == sum(round(r["amount"]*100) for r in data["flows"])
        return cash

    def find(ref):
        return svc._cash_items().filtered(lambda i: i.imported and i.reference == prefix + ref)

    def undo(row):
        adj = svc._adjustments().filtered(lambda a: row in a.group_id.items)
        rows = adj.group_id.items
        values = dict(ids=rows.ids)
        req = maker.desktop_request("undo_adjustment", f"undo:{min(rows.statement_id.ids)}", values, "undo")
        checker.desktop_decide(req, True, "approved")
        assert not rows.statement_id and adj.reversal_id.state == "posted"

    start = balance()
    y = find("Y")
    active = svc._adjustments().filtered(lambda a: y in a.group_id.items)
    rows = active.group_id.items
    book = rows.filtered("line_id")
    assert y.cents == -170700 and book.cents == -170000
    assert svc._adjusted_parts(active) == {"fee": -500, "earned": 300, "paid": -500}
    target = f"undo:{y.statement_id.id}"
    cuts = {str(y.id): "501", str(book.id): "500"}
    values = dict(ids=rows.ids, cuts=cuts, fee="2", earned="2", paid="1")
    action = "reduce_adjustment"
    for bad in (dict(fee="1.99"), dict(fee="6", earned="6"), dict(paid="-1"),
                dict(cuts={**cuts, "999999":"1"}), dict(ids=rows.ids*2),
                dict(cuts={str(y.id): "1801", str(book.id): "1800"})):
        reject(svc._describe, action, target, {**values, **bad})
    reject(svc._describe, "unmatch", target, dict(ids=rows.ids))
    reject(reader.desktop_request, action, target, values, "reader")
    req = maker.desktop_request(action, target, values, "mixed partial")
    reject(maker.desktop_decide, req, True, "self")
    reject(maker.desktop_request, action, target, values, "duplicate")
    checker.desktop_decide(req, True, "approved")
    assert balance() == start + 50100
    assert y.cents == -120600 and book.cents == -120000
    reject(checker.desktop_decide, req, True, "already decided")
    undo(y)
    assert balance() == start + 170700
    undo(find("X"))
    assert balance() == start + 302000
    print("Mixed reversal, over-limit, roles, duplicate, full undo, clearing and cash OK")

    # Equal principal with offsetting income and expense. Then release only
    # part of the income while retaining the full fee.
    deposits = svc._cash_items().filtered(lambda i: i.journal_id.code == "BNK2"
                                         and i.reference in (prefix+"A", prefix+"B"))
    assert len(deposits) == 4
    for st in deposits.statement_id:
        pair = deposits.filtered(lambda i: i.statement_id == st)
        svc._bank_group("unmatch", f"undo:{st.id}", {"ids": pair.ids}, execute=True)
    incoming = deposits.filtered("imported")
    req = maker.desktop_request("adjustment", f"bank:{min(incoming.ids)}",
                                dict(ids=deposits.ids, fee="5", earned="5"), "equal net")
    checker.desktop_decide(req, True, "approved")
    assert balance() == start + 302000
    entry = incoming[0]
    peer = deposits.filtered("line_id")[0]
    cuts = {str(entry.id): "100.01", str(peer.id): "100"}
    req = maker.desktop_request(action, f"undo:{min(incoming.statement_id.ids)}",
                                dict(ids=deposits.ids, cuts=cuts, earned="0.01"), "interest")
    checker.desktop_decide(req, True, "approved")
    assert balance() == start + 302000 - 10001
    print("Incoming 2:2 with zero net charges and partial interest OK")
