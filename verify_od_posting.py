"""Run with Odoo shell on the posting-time lab only."""


def check(env):
    from datetime import timedelta
    from odoo import fields
    assert env.cr.dbname == "express_bridge_lab_p30"
    reader = env["express.bridge"].with_user(env["res.users"].search([("login", "=", "lab19_reader")]))
    svc = reader._service()
    journal = svc._od_journal("BNK2")
    today = (fields.Datetime.now() + timedelta(hours=7)).date()
    yesterday = today - timedelta(days=1)

    def report():
        bank = next(b for b in reader.desktop_data()["overdraft"] if b["code"] == "BNK2")
        assert bank["historyVerified"]
        return {r["day"]: r.get("recorded", 0) for r in bank["history"]}

    try:
        before = report()
        move = env["account.move"].create(dict(
            journal_id=journal.id, date=yesterday, line_ids=[
                (0, 0, dict(account_id=journal.default_account_id.id, debit=125.25)),
                (0, 0, dict(account_id=svc._od_journal("BNK1").default_account_id.id, credit=125.25))]))
        assert not move.express_posted_at
        env.flush_all()
        for table in ("account_move", "account_move_line"):
            key = "id" if table == "account_move" else "move_id"
            env.cr.execute(f"UPDATE {table} SET create_date=create_date - interval '1 day' WHERE {key}=%s", [move.id])
        env.invalidate_all()
        assert report() == before
        start = fields.Datetime.now()
        move.action_post()
        stamp = move.express_posted_at
        assert start <= stamp <= fields.Datetime.now()
        move.write({"ref": "OD draft timing test"})
        assert move.express_posted_at == stamp
        after = report()
        assert after.get(yesterday.isoformat(), 0) == before.get(yesterday.isoformat(), 0)
        assert after[today.isoformat()] == before.get(today.isoformat(), 0) + 12525
        print("PASS prior-day draft, posting time, later edit and daily net", stamp)
    finally:
        env.cr.rollback()
