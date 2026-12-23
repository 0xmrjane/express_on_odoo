def check_revisions(page):
    """Run once on the Phase 14 copy of the Phase 13 browser fixture."""
    from playwright.sync_api import expect

    ui = page.locator(".edesk")
    ui.locator(".cards").wait_for(timeout=90000)
    form = ui.locator("form")
    submit = form.locator("[type=submit]")

    def menu(text):
        ui.locator(f"aside button[title='{text}']").click()
        expect(ui.locator("h2")).to_have_text(text)

    def balances(title, expected):
        menu(title)
        for code, value in expected.items():
            row = ui.locator(".plan tbody tr").filter(has_text=code)
            expect(row.locator("td").nth(6)).to_have_text(value)

    for code, title, method, edits, total, edited, restored in [
        ("RC-000002", "ใบรับเงิน", "4", {"IV0000002":"8000", "IV0000005":"2200"}, "10,200.00",
         {"IV0000002":"2,000.25","IV0000005":"30,702.50"},
         {"IV0000002":"10,000.25","IV0000005":"32,902.50"}),
        ("PV-000004", "ใบจ่ายเงิน", "3", {"HP0000001":"15000","RR0000002":"0","HP0000002":"1200.75"}, "16,200.75",
         {"HP0000001":"38,928.00","RR0000002":"3,276.10","HP0000002":"13,436.85"},
         {"HP0000001":"53,928.00","RR0000002":"3,276.10","HP0000002":"14,637.60"}),
    ]:
        menu("ประวัติรับ–จ่าย")
        ui.locator("tbody").get_by_text(code, exact=True).click()
        ui.locator(".edit-payment").click()
        expect(submit).to_be_disabled()
        form.locator("[name=method]").select_option(method)
        form.locator("[name=day]").fill("2026-12-24")
        form.locator("[name=note]").fill("P14 " + code)
        for bill, value in edits.items():
            form.locator(f"input[aria-label='{bill}']").fill(value)
        form.locator("[name=reason]").fill("Review " + code)
        submit.click()
        expect(ui.locator(".revision")).to_have_count(1, timeout=10000)
        expect(ui.locator(".facts b").last).to_have_text(total)
        balances(title, edited)
        ui.locator("nav button").filter(has_text=code).click()
        ui.locator(".cancel-payment").click()
        expect(submit).to_be_disabled()
        form.get_by_text("กลับ", exact=True).click()
        ui.locator(".cancel-payment").click()
        form.locator("[name=reason]").fill("Release " + code)
        submit.click()
        expect(ui.locator(".revision")).to_have_count(2)
        expect(ui.locator(".edit-payment")).to_have_count(0)
        balances(title, restored)
        print("PASS edited and released", code, flush=True)
    page.reload()
    menu("ประวัติรับ–จ่าย")
    expect(ui.locator("tbody tr")).to_have_count(4)
    for code in ["RC-000002", "PV-000004"]:
        ui.locator(".voucher-history tbody").get_by_text(code, exact=True).click()
        expect(ui.locator(".revision")).to_have_count(2)
        expect(ui.locator(".revision").first).to_contain_text("Release " + code)
        ui.locator(".revision summary").last.click()
        expect(ui.locator(".revision").last).to_contain_text("Review " + code)
        menu("ประวัติรับ–จ่าย")
    print("PASS persisted revision history")


def check_revision_records(env):
    """Verify the browser fixture. Roll back all concurrency and validation probes."""
    from odoo.exceptions import UserError

    assert env.cr.dbname == "express_bridge_lab_p14"
    bridge = env["express.bridge"]
    data = bridge.desktop_data()
    payment = env["account.payment"].search([])
    assert len(payment) == 4 and not payment.move_id
    assert not env["account.move"].search_count([("state", "=", "posted")])
    vouchers = {v["code"]: v for v in data["vouchers"]}
    for code, old, new in [("RC-000002", 12000.25, 10200), ("PV-000004", 21276.10, 16200.75)]:
        v = vouchers[code]
        assert v["state"] == "canceled"
        cancel, edit = v["history"]
        assert cancel["operation"] == "cancel" and edit["operation"] == "edit"
        assert edit["actor"] and cancel["time"] and edit["reason"] == "Review " + code
        assert edit["before"]["amount"] == old and edit["after"]["amount"] == new
        assert edit["after"] == cancel["before"] and not cancel["after"]["lines"]
        assert edit["after"]["date"] == "2026-12-24" and edit["after"]["journal"] == "Cash"
    docs = {r["code"]: r for k in ("sales", "bills") for r in data[k]}
    assert {k: v["reserved"] for k, v in docs.items() if v.get("reserved")} == {
        "IV0000002": 15679.75, "RR0000002": 3999.90}
    assert sum(v["amount"] for v in vouchers.values() if v["state"] == "draft") == 19679.65

    def reject(*args):
        try:
            with env.cr.savepoint():
                bridge.desktop_revise_payment(*args)
                raise AssertionError("Unsafe change accepted")
        except UserError:
            pass

    v = vouchers["RC-000003"]
    key, version = v["id"], v["version"]
    canceled = vouchers["RC-000002"]
    reject(canceled["id"], canceled["version"], "cancel", "Repeat", {})
    reject(key, version, "cancel", " ", {})

    def row(code, cents):
        doc = docs[code]
        return dict(id=doc["id"], version=doc["version"], cents=cents,
                    available=round(doc["amount"] * 100))

    values = dict(note="Validation", day=v["date"], method=v["method"])
    a = row("IV0000002", 100)
    for rows in [[], [a, a], [dict(a, cents=-1)], [dict(a, cents=a["available"] + 1)],
                 [dict(a, available=1)], [row("IV0000001", 100)], [a, row("IV0000001", 100)]]:
        reject(key, version, "edit", "Invalid", dict(values, allocations=rows))
    class Undo(Exception):
        pass

    try:
        with env.cr.savepoint():
            for amount in [100, 200]:
                version = bridge.desktop_revise_payment(
                    key, version, "edit", "Probe", dict(values, allocations=[dict(a, cents=amount)]))
                reject(key, v["version"], "cancel", "Stale", {})
            current = next(x for x in bridge.desktop_data()["vouchers"] if x["id"] == key)
            assert current["amount"] == 2 and len(current["history"]) == 2
            raise Undo()
    except Undo:
        pass
    assert env["express.payment.revision"].sudo().search_count([]) == 4
    print("PASS draft versions, released balances, audit history and rejected requests")
