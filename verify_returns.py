def check_returns(page, prefix='LAB-P8'):
    """Run once on an isolated copy after verify_transfer.py."""
    from playwright.sync_api import expect

    ui = page.locator(".edesk")
    ui.locator(".cards").wait_for(timeout=90000)

    def confirm(reason):
        form = ui.locator("form")
        submit = form.locator("button[type=submit]")
        expect(submit).to_be_disabled()
        form.locator("[name=reason]").fill(reason)
        submit.click()
        expect(form).to_have_count(0, timeout=15000)

    history = ui.locator("aside button").last
    history.click()
    expect(ui.locator("h2")).to_have_text("รายการยกเลิก")
    previous = ui.locator("tbody tr").count()
    # Cancel the receipt and reverse the movement in one transaction.
    ui.locator("aside button").nth(3).click()
    ui.get_by_text(prefix + "-BILL", exact=True).first.click()
    ui.locator(".cancel-start").click()
    ui.locator("form").get_by_text("กลับ", exact=True).click()
    expect(ui.locator(".transfer-done")).to_contain_text("EX02")
    ui.locator(".cancel-start").click()
    confirm("Phase 9 supplier return")
    expect(ui.locator(".cancelled-reason")).to_contain_text("supplier return")
    expect(ui.locator(".return-done")).to_contain_text("EX02")
    expect(ui.locator("article")).to_contain_text("ปรับมูลค่าสต็อก")

    # Return first, then cancel without a second movement.
    ui.locator("aside button").nth(2).click()
    ui.get_by_text(prefix + "-SALE", exact=True).first.click()
    ui.locator(".return-start").click()
    confirm("Phase 9 customer return")
    expect(ui.locator(".return-done")).to_contain_text("EX01")
    expect(ui.locator(".return-start")).to_have_count(0)
    expect(ui.locator("article em")).to_have_text("Draft")
    ui.locator(".cancel-start").click()
    expect(ui.locator("form")).to_contain_text("ไม่มีการเคลื่อนไหวสต็อกเพิ่มเติม")
    confirm("Phase 9 cancel after return")
    expect(ui.locator(".cancelled-reason")).to_contain_text("cancel after return")
    ui.locator("aside button").last.click()
    expect(ui.locator("tbody tr")).to_have_count(previous + 2)
    ui.locator("aside button").nth(4).click()
    ui.locator(".tools select").wait_for()
    ui.locator("[type=search]").fill("01-INTL-CL-600")
    expect(ui.locator("tbody tr td:nth-child(4)")).to_have_text(["14", "0"])
    print("PASS returns and cancellations")


def check_return_records(env):
    """Compare the Phase 9 lab to the Express snapshot. Run in Odoo shell."""
    from pathlib import Path
    from odoo.addons.express_bridge.reader import rows
    from odoo.exceptions import UserError

    assert env.cr.dbname == "express_bridge_lab_p9"
    folder = Path(env["ir.config_parameter"].get_param("express_bridge.folder"))
    locations = {w.code: w.lot_stock_id for w in env["stock.warehouse"].search([])}
    products = {}
    checks = 0
    for row in rows(folder / "STLOC.DBF"):
        sku = row["STKCOD"]
        product = env.ref("express_test.stmas_" + sku.hex()).product_variant_id
        products[sku] = product
        location = locations["EX" + row["LOCCOD"].decode()]
        assert product.with_context(location=location.id).qty_available == row["LOCBAL"]
        checks += 1
    assert checks == 50
    for row in rows(folder / "STMAS.DBF"):
        if row["STKCOD"] in products:
            product = products[row["STKCOD"]]
            assert product.quantity_svl == row["TOTBAL"]
            assert round(product.value_svl, 2) == round(row["TOTVAL"], 2)
            if row["TOTBAL"] > 0:
                assert abs(product.standard_price - row["UNITPR"]) < 0.00051
    assert not env["stock.valuation.layer"].search_count([("account_move_id", "!=", False)])
    assert not env["account.move"].search_count([("state", "=", "posted")])
    assert env["account.move"].search_count([("state", "=", "draft")]) == 17
    bridge = env["express.bridge"]
    docs = env["account.move"].search([("express_desktop_entry", "=", True)])
    assert len(docs) >= 2
    for doc in docs:
        assert doc.state == "cancel" and doc.express_return_id.state == "done"
        assert doc.express_return_id.return_id == doc.express_stock_picking_id
        for action in ("cancel", "return"):
            try:
                with env.cr.savepoint():
                    bridge.desktop_reverse(doc.id, doc.write_date.isoformat(), action, "Repeat test")
                    raise AssertionError("Repeated reversal accepted")
            except UserError:
                pass
    print("PASS balances, valuation, drafts and duplicate protection")
