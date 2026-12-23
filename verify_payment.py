def check_payments(page):
    """Run once on the fresh Phase 13 lab. Save four draft payments."""
    from playwright.sync_api import expect
    ui = page.locator(".edesk")
    ui.locator(".cards").wait_for(timeout=90000)
    panel = ui.locator(".plan")
    prepare = panel.locator(".prepare-voucher")
    form = ui.locator("form")

    def menu(title):
        ui.locator(f"aside button[title='{title}']").click()
        expect(ui.locator("h2")).to_have_text(title)

    def fill(code, amount):
        panel.locator(f"input[aria-label='{code}']").fill(amount)

    def save(title, pairs, total, note, journal):
        menu(title)
        for code, amount in pairs:
            fill(code, amount)
        expect(prepare).to_be_enabled()
        prepare.click()
        expect(form.locator("tbody tr")).to_have_count(len(pairs))
        form.locator("[name=method]").select_option(index=journal)
        form.locator("[name=note]").fill(note)
        form.locator("[type=submit]").click()
        expect(ui.locator(".voucher-history .facts b").last).to_have_text(total, timeout=12000)
        print("PASS", note, total, flush=True)

    menu("ใบรับเงิน")
    fill("IV0000002", "24000")
    fill("IV0000001", "200")
    expect(prepare).to_be_disabled()
    fill("IV0000001", "")
    fill("IV0000002", "25680.01")
    expect(prepare).to_be_disabled()
    save("ใบรับเงิน", [("IV0000002", "10000.25"), ("IV0000005", "2000")],
         "12,000.25", "P13-R1", 1)
    save("ใบรับเงิน", [("IV0000002", "15679.75")], "15,679.75", "P13-R2", 2)
    save("ใบจ่ายเงิน", [("HP0000001", "18000"), ("RR0000002", "3276.10")],
         "21,276.10", "P13-P1", 1)
    save("ใบจ่ายเงิน", [("RR0000002", "3999.90")], "3,999.90", "P13-P2", 2)
    page.reload()
    menu("ประวัติรับ–จ่าย")
    history = ui.locator(".voucher-history")
    expect(history.locator("tbody tr")).to_have_count(4)
    history.locator("input").fill("IV0000002")
    expect(history.locator("tbody tr")).to_have_count(2)
    history.locator("tbody button").last.click()
    expect(history.locator("tbody tr")).to_have_count(2)
    history.locator("tbody button").first.click()
    expect(ui.locator(".facts")).to_be_visible()
    print("PASS persisted history and drilldown")


def check_payment_records(env):
    """Read back persisted vouchers and roll back all additional probes."""
    from uuid import uuid4
    from odoo.exceptions import UserError

    assert env.cr.dbname == "express_bridge_lab_p13"
    bridge = env["express.bridge"]
    model = env["account.payment"]
    payments = model.search([])
    assert len(payments) == 4 and not payments.move_id
    assert all(p.state == "draft" for p in payments)
    assert not env["account.move"].search_count([("state", "=", "posted")])
    data = bridge.desktop_data()
    docs = {r["code"]: r for r in data["sales"] + data["bills"]}
    expected = {"P13-R1": 12000.25, "P13-R2": 15679.75,
                "P13-P1": 21276.10, "P13-P2": 3999.90}
    for v in data["vouchers"]:
        assert v["amount"] == expected.pop(v["note"])
        assert round(sum(a["amount"] for a in v["allocations"]), 2) == v["amount"]
    assert not expected
    for code, amount in [("IV0000002", 25680), ("IV0000005", 2000),
                         ("RR0000002", 7276), ("HP0000001", 18000)]:
        assert docs[code]["reserved"] == amount

    def row(code, amt):
        d = docs[code]
        return dict(id=d["id"], version=d["version"], cents=amt,
                    available=round((d["amount"] - d.get("reserved", 0)) * 100))

    method = next(m["id"] for m in data["methods"] if m["direction"] == "inbound")

    def save(key, lines):
        return bridge.desktop_payment(key, "inbound", method, data["today"], "Probe", lines)

    class Undo(Exception):
        pass

    a = row("IV0000005", 100)
    for lines in [[a, a], [a, row("IV0000001", 200)], [row("RR0000002", 1)],
                  [row("IV0000002", 1)], [dict(a, cents=-1)], [dict(a, version="old")]]:
        try:
            with env.cr.savepoint():
                save(str(uuid4()), lines)
                raise AssertionError("Invalid allocation accepted")
        except UserError:
            pass
    try:
        with env.cr.savepoint():
            token = str(uuid4())
            first = save(token, [a])
            assert save(token, [a]) == first
            assert model.search_count([]) == 5 and not model.browse(first).move_id
            try:
                save(str(uuid4()), [a])
            except UserError:
                pass
            else:
                raise AssertionError("Stale remaining balance accepted")
            raise Undo()
    except Undo:
        pass
    assert model.search_count([]) == 4
    print("PASS saved drafts, allocation limits, idempotency and stale balances")
