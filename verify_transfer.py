def check_transfer(page, prefix):
    """Run once on a disposable Phase 5 lab copy with 14 and 0 units of the sample SKU."""
    from playwright.sync_api import expect

    ui = page.locator(".edesk")
    ui.locator(".cards").wait_for(timeout=90000)
    for index, suffix, qty, wh in [(2, "SALE", 2, "EX01"), (3, "BILL", 3, "EX02")]:
        ui.locator("aside button").nth(index).click()
        ui.locator("header .primary").click()
        form = ui.locator("form")
        form.locator("[name=ref]").fill(prefix + "-" + suffix)
        form.locator("[name=party]").select_option(index=1)
        product = form.locator("[name=product]")
        option = product.locator("option").filter(has_text="01-INTL-CL-600")
        product.select_option(value=option.get_attribute("value"))
        form.locator("[name=price]").fill("3600")
        form.locator("[name=qty]").fill(str(qty))
        form.locator("[name=discount]").fill("10")
        form.locator("[type=submit]").click()
        ui.locator(".transfer-start").click()
        select = form.locator("[name=warehouse]")
        submit = form.locator("[type=submit]")
        expect(submit).to_be_disabled()
        if index == 2:
            select.select_option("EX02")
            submit.click()
            expect(form.locator("[role=alert]")).to_contain_text("สินค้าไม่พอ")
            form.get_by_text("ยกเลิก").click()
            ui.locator(".transfer-start").click()
        select.select_option(wh)
        submit.click()
        expect(ui.locator(".transfer-done")).to_contain_text(wh, timeout=10000)
        expect(ui.locator("header .primary")).to_have_count(0)
        expect(ui.locator(".transfer-start")).to_have_count(0)
        print(ui.locator(".transfer-done").inner_text(), flush=True)
    ui.locator("aside button").nth(4).click()
    ui.locator("[type=search]").fill("01-INTL-CL-600")
    expect(ui.locator("tbody tr")).to_have_count(2)
    expect(ui.locator("tbody tr td:nth-child(4)")).to_have_text(["12", "3"])
    print("PASS stock", flush=True)


def check_transfer_records(env):
    """Read back the isolated sample and try duplicate operations in rollback-only checks."""
    from odoo.exceptions import UserError
    assert env.cr.dbname == "express_bridge_lab_p8"
    bridge = env["express.bridge"]
    data = bridge.desktop_data()
    assert env["account.move"].search_count([]) == 19
    assert not env["account.move"].search_count([("state", "!=", "draft")])
    for key, code, qty, value in [("sales", "EX01", -2, -6771.43), ("bills", "EX02", 3, 9720)]:
        local, = [r for r in data[key] if r["local"]]
        imported = next(r for r in data[key] if not r["local"])
        picking = env["account.move"].browse(local["id"]).express_stock_picking_id
        assert picking.state == "done" and picking.picking_type_id.warehouse_id.code == code
        layers = picking.move_ids.stock_valuation_layer_ids
        assert sum(layers.mapped("quantity")) == qty
        assert round(sum(layers.mapped("value")), 2) == value
        assert not layers.account_move_id
        for row in (local, imported):
            try:
                with env.cr.savepoint():
                    bridge.desktop_transfer(row["id"], row["version"], key, code)
                    raise AssertionError("Unexpected stock transfer")
            except UserError:
                pass
        try:
            with env.cr.savepoint():
                bridge.desktop_save(dict(local, kind=key))
                raise AssertionError("Unexpected edit after transfer")
        except UserError:
            pass
    print("PASS draft states, stock valuation and transfer guards")
