"""Run against the isolated December 2026 lab fixture only."""


def check_register(page):
    from playwright.sync_api import expect

    assert page.url.startswith("http://127.0.0.1:8089/")
    page.on("dialog", lambda dialog: dialog.accept())
    page.locator(".cards").wait_for(timeout=90000)
    area = page.locator(".statement")

    def menu(name):
        page.locator(f'aside [title="{name}"]').click(timeout=10000)
        if name != "ลงบัญชี":
            expect(area.locator("h4")).to_contain_text(name)

    def january():
        area.locator("input[type=month]").fill("2026-01")
        area.get_by_text("แสดงรายงาน", exact=True).click()
        expect(area.locator(".notice")).to_contain_text("2026-01")

    menu("ลงบัญชี")
    row = page.locator('tr[data-key="m13"]')
    expect(row).to_be_attached()
    if row.locator("button").count():
        row.locator("button").click()
        dialog = page.get_by_role("dialog")
        dialog.locator("[name=base]").fill("3000")
        dialog.locator("[name=rate]").fill("3")
        dialog.locator("button[type=submit]").click()
    expect(row).to_contain_text("3,186.10")
    menu("50 ทวิ")
    for i, (base, form) in enumerate([("24000", "3"), ("3000", "53")]):
        if i:
            area.locator("select").first.select_option(index=i)
            expect(area.locator("table")).to_contain_text("BILL/2026/01/0001")
        serial = f"WHT-{i+1:06}"
        if not area.locator("table").get_by_text(serial).count():
            for key, value in dict(base=base, rate="3", paid="2026-12-23", income="Lab service").items():
                area.locator(f"input[name={key}]").fill(value, timeout=5000)
            area.locator("select[name=form]").select_option(form)
            area.get_by_text("ออกเลขทะเบียน").click()
        expect(area.locator("table")).to_contain_text(serial, timeout=10000)
        print(serial, flush=True)
    page.reload()
    for name, amount in [("ทะเบียน 50 ทวิ","810.00"), ("ภ.ง.ด.3","720.00"), ("ภ.ง.ด.53","90.00")]:
        menu(name)
        expect(area.locator("tbody tr").last).to_contain_text(amount)
        print(name, amount, flush=True)
    menu("ภ.พ.30")
    january()
    expect(area.locator("table")).to_contain_text("168.00")
    menu("ปิดงวดบัญชี")
    january()
    if "2026-01-31" not in area.locator("table").inner_text():
        area.get_by_text("ยืนยันปิดงวด").click()
    expect(area.locator("table")).to_contain_text("2026-01-31")
    menu("ลงบัญชี")
    expect(page.locator('tr[data-key="m3"]')).to_contain_text("ปิดงวดแล้ว")
    print("VAT and January lock OK")


def check_register_records(env):
    from odoo.exceptions import UserError

    assert env.cr.dbname == "express_bridge_lab_p18"
    service = env["express.bridge"].with_user(2)
    records = service._certificates()
    assert len(records) == 2
    assert str(env.company.fiscalyear_lock_date) == "2026-01-31"
    lines = env["account.move.line"].search([("parent_state", "=", "posted")])
    assert len(lines.move_id) == 11
    assert all(round(sum(m.line_ids.mapped("balance")), 2) == 0 for m in lines.move_id)
    assert round(sum(lines.mapped("debit")), 2) == round(sum(lines.mapped("credit")), 2) == 95307.65
    due = -sum(lines.filtered(lambda l: l.account_id.code == "251100").mapped("balance"))
    assert due == sum(r.snapshot["tax"] for r in records) == 810
    assert service._calculate("100.50", "1") == 1.01
    assert service.desktop_statement("pp30", "2026-01")["rows"][-2][1] == 168
    assert service.desktop_statement("register", "2026-01")["rows"][-1][-1] == 0
    docs = service.desktop_data()["ledger"]
    locked = [r for r in docs if r["blocked"] == "closed"]
    assert len(locked) == 5
    for r in locked:
        try:
            with env.cr.savepoint():
                service.desktop_post(r["key"], r["version"])
                raise AssertionError("Backdated post allowed")
        except UserError:
            pass
    for c in records:
        assert c.serial in str(service.desktop_statement("cert", choice=str(c.line_id.id))["rows"])
        try:
            with env.cr.savepoint():
                service.desktop_issue(str(c.line_id.id), dict(form=c.form, income="Test", paid=str(c.paid),
                                                             base=c.snapshot["base"], rate=3))
                raise AssertionError("Duplicate allowed")
        except UserError:
            pass
    print("11 entries, both certificates, five locked drafts and duplicate checks OK")
