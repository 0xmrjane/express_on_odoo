"""Run in a fresh Odoo shell after the overdraft UI test."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from odoo import api
from odoo.exceptions import AccessError, UserError
from odoo.service.model import retrying


def verify(env, prefix="QA27-"):
    if env.cr.dbname != "express_bridge_lab_p27":
        raise ValueError("Wrong lab")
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
        except (AccessError, UserError):
            return
        raise AssertionError("Unexpected acceptance")

    def limit(code, value):
        return ("od_limit", "OD:" + code, dict(bank=code, limit=value), "lab limit")

    assert svc._od_status("BNK1")["available"] == 0
    assert svc._od_status("BNK2")["available"] == 880335
    for val in ("-1", "1.001", "NaN", "20000000.01", "1e4"):
        reject(maker.desktop_request, *limit("BNK2", val))
    reject(maker.desktop_request, *limit("PETTY", "1000"))
    reject(reader.desktop_request, *limit("BNK2", "1000"))
    assert maker.desktop_request(*limit("BNK1", "1005.34"))["blocked"]
    req = maker.desktop_request(*limit("BNK2", "100"))
    assert svc._od_status("BNK2")["available"] == 880335
    snapshot = next(r for r in checker.desktop_data()["queue"] if r["id"] == req)
    assert snapshot["od"] == dict(available=890335, limit=10000)
    reject(maker.desktop_decide, req, True, "self")
    reject(maker.desktop_request, *limit("BNK2", "101"))
    checker.desktop_decide(req, True, "approved")
    assert svc._od_status("BNK2")["available"] == 890335
    assert svc._od_status("BNK1")["available"] == 0
    req = maker.desktop_request(*limit("BNK2", "0"))
    checker.desktop_decide(req, True, "close")
    assert svc._od_status("BNK2")["limit"] == 0
    for op in ["pay", "transfer"]:
        args = dict(day="2026-12-23", bank="BNK1", other="BNK2", bill="m13", amount="0.01")
        assert maker.desktop_request(op, prefix+op, args, "over limit")["blocked"]
    # A real reconciliation reversal after submission must invalidate the
    # previous availability even though the transfer payload is unchanged.
    args = dict(day="2026-12-23", bank="BNK2", other="BNK1", amount="8500")
    req = maker.desktop_request("transfer", prefix+"STALE", args, "test stale balance")
    assert svc._od_status("BNK2")["available"] == 30335
    pair = svc._cash_items().filtered(lambda i: i.reference == prefix+"T" and i.journal_id.code == "BNK2")
    undo = maker.desktop_request("unmatch", f"undo:{pair.statement_id.id}", {"ids": pair.ids}, "reverse deposit")
    checker.desktop_decide(undo, True, "reverse")
    assert svc._od_status("BNK2")["available"] == -49665
    assert checker.desktop_decide(req, True, "recheck")["blocked"]
    assert svc._od_status("BNK2")["available"] == 800335
    assert not svc.env["account.move"].search_count([("ref", "=", "ED/" + prefix + "STALE")])
    assert svc.env["express.review.event"].search_count([("request_id","=",req), ("event","=","blocked")]) == 1
    print("OD validation, isolation, roles, close, blocked debit, stale approval and audit OK")


def race(env, prefix="OD-RACE-"):
    """Persist two competing requests and reject the winner without posting."""
    if env.cr.dbname != "express_bridge_lab_p27":
        raise ValueError("Wrong lab")
    registry = env.registry
    maker, checker = [env["res.users"].search([("login", "=", "lab19_" + r)]).id
                      for r in ("maker","checker")]
    barrier = Barrier(2)

    def run(key):
        with registry.cursor() as cr:
            user_env = api.Environment(cr, maker, {})
            cr.execute("SELECT count(*) FROM express_approval")
            barrier.wait(timeout=15)
            args = dict(day="2026-12-23", bank="BNK2", other="BNK1", amount="6000")
            return retrying(lambda: user_env["express.bridge"].desktop_request(
                "transfer", prefix + key, args, "concurrency check"), user_env)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, ("A", "B")))
    wins = [r for r in results if type(r) is int]
    with registry.cursor() as cr:
        svc = api.Environment(cr, checker, {})["express.bridge"]
        for req in wins:
            svc.desktop_decide(req, False, "Release test reservation")
        cr.commit()
    assert len(wins) == 1 and sum(isinstance(r, dict) and "blocked" in r for r in results) == 1
    print("Concurrent 6000 + 6000 against 8803.35: one reserved, one blocked, reservation released")
