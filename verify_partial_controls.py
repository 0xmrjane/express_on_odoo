"""Run after verify_partial.py in a fresh Odoo shell. Always roll back the checks."""
from odoo.exceptions import UserError, AccessError


def verify(env, prefix="QA23-"):
    if env.cr.dbname != "express_bridge_lab_p23":
        raise ValueError("Phase 23 lab only")
    try:
        _check(env, prefix)
    finally:
        env.cr.rollback()


def _check(env, prefix):
    maker, checker, reader = [env["express.bridge"].with_user(
        env["res.users"].search([("login", "=", "lab19_" + role)]))
        for role in ("maker", "checker", "reader")]
    svc = maker._service()

    def reject(fn, *args):
        try:
            fn(*args)
        except (UserError, AccessError):
            return
        raise AssertionError("Unexpected acceptance")

    rows = svc._cash_items().filtered(lambda i: i.journal_id.code == "BNK1"
                                      and i.reference.startswith(prefix))
    assert len(rows) == 6 and len(rows.statement_id) == 4
    groups = svc._groups().filtered(lambda g: not g.reversals and g.items & rows)
    assert len(groups) == 2
    for g in groups:
        svc._bank_group("unmatch", f"undo:{min(g.originals.ids)}", {"ids": g.items.ids}, execute=True)
    assert not rows.statement_id
    svc._bank_group("group", f"group:{min(rows.ids)}", {"ids": rows.ids}, execute=True)
    target = f"undo:{min(rows.statement_id.ids)}"
    by_ref = {i.reference[len(prefix):]: i for i in rows}

    def request(keys):
        return ("partial_undo", target, dict(ids=rows.ids, selected=[by_ref[k].id for k in keys]))

    for keys in ("", "X", "XA", "XXA", "XYZWAB", "XY"):
        reject(svc._describe, *request(keys))
    wrong = request("XYA")
    wrong[2]["selected"][0] = -1
    reject(svc._describe, *wrong)
    old = request("ZWB")
    reject(reader.desktop_request, *old, "reader")
    req = maker.desktop_request(*old, "reverse 200")
    reject(maker.desktop_decide, req, True, "self")
    reject(maker.desktop_request, *request("XYA"), "overlap")
    kept = by_ref["X"].statement_id | by_ref["Y"].statement_id
    checker.desktop_decide(req, True, "approved")
    reject(svc._describe, *old)
    assert not by_ref["B"].line_id.reconciled and by_ref["A"].line_id.reconciled
    assert (by_ref["X"].statement_id | by_ref["Y"].statement_id) == kept
    assert all(st.is_reconciled for st in kept)
    print("Both subgroups, reversal, re-group, invalid selections, access, overlap and stale request OK")
