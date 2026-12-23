"""Phase 16 browser checks on the prepared Phase 15 copy."""


def check_reports(page):
    from playwright.sync_api import expect

    assert page.url.startswith("http://127.0.0.1:8087/")
    def menu(title):
        page.locator(f'aside [title="{title}"]').click(timeout=60000)

    menu("ลงบัญชี")
    dialog = page.get_by_role("dialog")
    for key, amount, due in [("m1", "330", "11,440.00"), ("m11", "720", "26,886.00")]:
        row = page.locator(f'tr[data-key="{key}"]')
        expect(row).to_be_attached()
        if row.get_by_text("Post", exact=True).count():
            row.get_by_text("Post", exact=True).click()
            dialog.locator("button[type=submit]").click()
            expect(row.locator("em")).to_be_visible()
        if row.get_by_text("หัก ณ ที่จ่าย").count():
            row.get_by_text("หัก ณ ที่จ่าย").click()
            dialog.locator("input").fill(amount)
            dialog.locator("button[type=submit]").click()
        expect(row.locator("td").nth(5)).to_have_text(due)
        print(key, due)
    page.reload()
    menu("สมุดรายวัน")
    footer = page.locator(".financial tfoot")
    expect(footer).to_contain_text("95,217.65")
    menu("บัญชีแยกประเภท")
    for code, net in [("131000","2,282.00"), ("251000","-2,450.00"),
                      ("131100","330.00"), ("251100","-720.00")]:
        page.locator(".financial select").select_option(code)
        expect(footer.locator("td").last).to_have_text(net)
    menu("งบทดลอง")
    expect(footer.locator("td").nth(3)).to_have_text("68,332.10")
    expect(footer.locator("td").nth(4)).to_have_text("68,332.10")
    print(footer.inner_text())
    expect(footer.locator("td").nth(1)).to_have_text("95,217.65")
    expect(footer.locator("td").nth(2)).to_have_text("95,217.65")
    page.locator(".financial input").first.fill("2026-12-01")
    expect(page.locator('tr[data-account="131000"] td').nth(1)).to_have_text("1,806.00")
    print("Posted entries, tax accounts and opening OK")


def check_accounts(env):
    from odoo.exceptions import UserError

    assert env.cr.dbname == "express_bridge_lab_p16"
    moves = env["account.move"].search([("state", "=", "posted")])
    assert len(moves) == 10
    for m in moves:
        assert m.currency_id.is_zero(sum(m.line_ids.mapped("balance")))
    lines = moves.line_ids
    for field in ("debit", "credit"):
        assert round(sum(lines.mapped(field)), 2) == 95217.65
    balances = {a.code: round(sum(lines.filtered(lambda l: l.account_id == a).mapped("balance")), 2)
                for a in lines.account_id}
    assert balances == {"131000": 2282, "251000": -2450, "131100": 330, "251100": -720,
                        "121000": 21440.25, "211000": -30162.10, "101501": 11679.85,
                        "400000": -35000, "600000": 32600}
    for kind, code in [("out_invoice", "121000"), ("in_invoice", "211000")]:
        docs = moves.filtered(lambda m: m.move_type == kind)
        assert round(sum(docs.mapped("amount_residual")), 2) == abs(balances[code])
    service = env["express.bridge"].with_user(2)
    rows = {r["key"]: r for r in service.desktop_data()["ledger"]}
    for key, value in [("m1", 330), ("m11", 720), ("m2", -1), ("m2", 999999), ("m2", 0.001)]:
        try:
            with env.cr.savepoint():
                service.desktop_withhold(key, rows[key]["version"], value)
                raise AssertionError("Accepted duplicate or invalid amount")
        except UserError:
            pass
    print("All ten moves, nine balances, AR/AP and five rejected requests OK")
