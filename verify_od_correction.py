"""Odoo shell checks for the cloned legacy report. Roll back every test change."""


def check(env):
    from odoo.exceptions import UserError, AccessError
    assert env.cr.dbname == "express_bridge_lab_p31"
    maker, checker, reader = [
        env["express.bridge"].with_user(env["res.users"].search([("login", "=", "lab19_" + role)]))
        for role in ("maker", "checker", "reader")]

    def submit(user=maker, mid=226, time="2026-12-24T00:00:00", bank="BNK2"):
        return user.desktop_request("od_time", f"ODTime:{mid}",
                                    dict(move=mid, time=time, bank=bank), "Lab posting log")

    def denied(fn):
        try:
            fn()
        except (UserError, AccessError):
            return
        raise AssertionError("Unexpected authorization")

    def report():
        bank = next(b for b in reader.desktop_data()["overdraft"] if b["code"] == "BNK2")
        assert bank["historyVerified"]
        return {r["day"]: r.get("recorded", 0) for r in bank["history"]}

    try:
        move = env["account.move"].browse(226)
        original = move.date
        before = report()
        denied(lambda: submit(reader))
        denied(lambda: submit(bank="BNK1"))
        denied(lambda: submit(time="2026-12-22T12:05"))
        denied(lambda: submit(time="2099-12-25T00:00"))
        denied(lambda: submit(mid=230, time="2026-12-24T07:18"))
        req = submit()
        denied(submit)
        denied(lambda: maker.desktop_decide(req, True, "self"))
        assert not move.express_posted_at and report() == before
        checker.desktop_decide(req, True, "Lab evidence confirmed")
        assert str(move.express_posted_at) == "2026-12-23 17:00:00"
        assert move.date == original
        after = report()
        assert after["2026-12-23"] == before["2026-12-23"] - 80000
        assert after["2026-12-24"] == before["2026-12-24"] + 80000
        denied(submit)
        print("PASS roles, duplicate, wrong bank, bounds, immutable time, midnight and daily balances")
    finally:
        env.cr.rollback()
