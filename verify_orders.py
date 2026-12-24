"""Run check(env) in an Odoo shell. All transactions are rolled back."""


def check(env):
    from odoo.exceptions import UserError, AccessError
    assert env.cr.dbname == "express_bridge_lab_p33"
    maker, checker, reader = [
        env["express.bridge"].with_user(env["res.users"].search([("login", "=", "lab19_" + role)]))
        for role in ("maker", "checker", "reader")]

    def denied(call):
        try:
            call()
        except (UserError, AccessError):
            return
        raise AssertionError("Expected refusal")

    def fetch(kind, mid):
        return next(r for r in reader.desktop_data()[kind] if r["id"] == mid)

    try:
        data = maker.desktop_data()
        product = next(p for p in data["products"] if p["code"] == "01-INTL-P3-750")
        for kind in ("quotes", "purchaseOrders", "saleOrders"):
            buy = kind == "purchaseOrders"
            partner = data["vendors" if buy else "customers"][0]
            line = dict(product=product["id"], qty=2, price=100, discount=10)
            vals = dict(kind=kind, partner=partner["id"], wh="EX02", due=str(data["today"]),
                        lines=[line, dict(line, qty=1, discount=0)])
            denied(lambda: reader.desktop_order(vals))
            denied(lambda: maker.desktop_order(dict(vals, lines=[dict(line, qty=-1)])))
            oid = maker.desktop_order(vals)
            row = fetch(kind, oid)
            assert row["amount"] == 299.6 and row["wh"] == "EX02", row
            maker.desktop_order(dict(row, lines=[line]))
            denied(lambda: maker.desktop_order(row))
            row = fetch(kind, oid)
            assert row["amount"] == 192.6 and row["tax"] == 12.6, row

            def request():
                return maker.desktop_request("order_confirm", f"{kind}:{oid}",
                    dict(kind=kind, id=oid, version=row["version"]), "review")

            rid = request()
            denied(lambda: maker.desktop_order(row))
            denied(lambda: maker.desktop_decide(rid, True, "self"))
            checker.desktop_decide(rid, False, "reject")
            checker.desktop_decide(request(), True, "confirmed")
            final = fetch("purchaseOrders" if buy else "saleOrders", oid)
            assert final["code"] == row["code"] and final["pickings"], final
            picking = env["stock.picking"].search([("name", "=", final["pickings"])])
            assert picking.picking_type_id.code == ("incoming" if buy else "outgoing")
            assert picking.picking_type_id.warehouse_id.code == "EX02"
            assert picking.state not in ("done", "cancel")
            denied(lambda: maker.desktop_order(final, True))
            other = maker.desktop_order(vals)
            maker.desktop_order(fetch(kind, other), True)
            assert fetch(kind, other)["state"] == "cancel"
            print("PASS", kind, final["state"], final["pickings"])
    finally:
        env.cr.rollback()
