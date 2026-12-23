"""Odoo shell checks in a Phase 22 lab with the Phase 20 and verify_groups fixtures."""
from odoo.exceptions import UserError, AccessError


def verify(env, prefix="QA22-"):
    assert env.cr.dbname == "express_bridge_lab_p22"
    users = env["res.users"]
    maker, checker, reader = [env["express.bridge"].with_user(
        users.search([("login", "=", "lab19_" + role)])) for role in ("maker","checker","reader")]
    svc = maker._service()
    model = svc.env["express.cash.item"]

    def reject(fn, *args):
        try:
            fn(*args)
        except (UserError, AccessError):
            return
        raise AssertionError("Unexpected acceptance")

    def find(ref):
        item = model.search([("reference", "=", ref), ("imported", "=", True)])
        item.ensure_one()
        return item

    def payload(ref):
        st = find(ref).statement_id
        group = svc._groups().filtered(lambda g: st in g.originals and not g.reversals)
        rows = group.items or model.search([("statement_id", "=", st.id)])
        return "unmatch", "undo:" + str(min(rows.statement_id.ids)), {"ids": rows.ids}

    old = payload("B-LAB21C")
    reject(reader.desktop_request, *old, "role check")
    request = maker.desktop_request(*old, "legacy reversal")
    reject(maker.desktop_decide, request, True, "self approval")
    checker.desktop_decide(request, True, "legacy approved")
    reject(svc._describe, *old)
    assert not find("B-LAB21C").statement_id
    print("Legacy undo, role separation and stale undo OK")

    args = payload(prefix + "OUT")
    reject(svc._describe, *args[:2], {"ids": args[2]["ids"][:-1]})
    svc._bank_group(*args, execute=True)
    original = find(prefix + "OUT")
    books = model.browse(args[2]["ids"]) - original
    assert len(books) == 2 and all(not b.line_id.reconciled for b in books)
    svc._bank_group(*payload("P20"), execute=True)
    pay = model.search([("reference","=","P20"), ("imported","=",False)])
    books |= pay
    mixed = model.create(dict(journal_id=original.journal_id.id, day=original.day,
                              cents=-130000, imported=True, reference="MIX-CHECK"))
    rows = books | mixed
    key = "group:" + str(min(rows.ids))
    reject(svc._describe, "group", key, {"ids": rows.ids + [mixed.id]})
    reject(svc._describe, "group", key, {"ids": (rows - pay).ids})
    reject(svc._describe, "group", key, {"ids": (rows | original).ids})
    mixed.cents = 130000
    reject(svc._describe, "group", key, {"ids": rows.ids})
    mixed.cents = -130000
    mixed.journal_id = svc._journal("BNK2")
    reject(svc._describe, "group", key, {"ids": rows.ids})
    mixed.journal_id = original.journal_id
    svc._bank_group("group", key, {"ids": rows.ids}, execute=True)
    lines = maker.desktop_data()["flows"]
    assert any(l["ref"] == "P20" and not l["internal"] and l["amount"] == -1000 for l in lines)
    assert sum(l["amount"] for l in lines if l["bank"] == "BNK1" and l["internal"]
               and l["ref"] in (prefix+"A",prefix+"B")) == -300
    print("Partial, duplicate, amount, many-to-many, sign, journal and mixed cash flow OK")
