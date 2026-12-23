"""Phase 15 checks for a fresh, isolated copy of the Phase 14 fixture."""


def check_post(page):
    from playwright.sync_api import expect

    assert page.url.startswith("http://127.0.0.1:8086/")
    page.locator(".cards").wait_for(timeout=90000)
    page.locator('aside [title="ลงบัญชี"]').click()
    for key in ("m2", "m13", "p3", "p5"):
        row = page.locator(f'tr[data-key="{key}"]')
        if row.locator("em").count():
            continue
        row.get_by_text("Post", exact=True).click(timeout=8000)
        dialog = page.get_by_role("dialog")
        expect(dialog).to_contain_text(row.locator("td").first.inner_text())
        dialog.locator("button[type=submit]").click()
        expect(row.locator("em")).to_be_visible(timeout=10000)
        print(key, row.locator("em").inner_text(), flush=True)
    page.reload()
    page.locator('aside [title="ลงบัญชี"]').click()
    for key, balance in (("m2", "10,000.25"), ("m13", "3,276.10")):
        expect(page.locator(f'tr[data-key="{key}"] td').nth(5)).to_have_text(balance)
    print("Reloaded posted balances OK")


def check_post_records(env):
    from odoo.exceptions import UserError

    assert env.cr.dbname == "express_bridge_lab_p15"
    posted = env["account.move"].search([("state", "=", "posted")])
    assert len(posted) == 4
    lines = posted.line_ids
    for move in posted:
        assert round(sum(move.line_ids.mapped("balance")), 2) == 0
    for side in ("debit", "credit"):
        assert round(sum(lines.mapped(side)), 2) == 52635.65
    for ref, kind, sign, paid, due in [
        ("IV0000002", "asset_receivable", 1, 15679.75, 10000.25),
        ("RR0000002", "liability_payable", -1, 3999.90, 3276.10),
    ]:
        doc = posted.filtered(lambda m: m.ref == ref)
        assert doc.amount_residual == due
        group = lines.filtered(lambda l: l.account_id.account_type == kind)
        assert round(sign * sum(group.mapped("balance")), 2) == due
        assert round(sign * sum(group.mapped("amount_residual")), 2) == due
        match = group.matched_debit_ids | group.matched_credit_ids
        assert match.amount == paid
        assert doc in (match.debit_move_id.move_id | match.credit_move_id.move_id)
    service = env["express.bridge"].with_user(2)
    for row in service.desktop_data()["ledger"]:
        if row["number"]:
            try:
                with env.cr.savepoint():
                    service.desktop_post(row["key"], row["version"])
                    raise AssertionError("Duplicate accepted")
            except UserError:
                pass
    print("Balanced entries, matched AR/AP and duplicate guards OK")
