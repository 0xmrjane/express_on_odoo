import re


def check_credits(page):
    """Run on a fresh Phase 10 copy with the two LAB-P8 drafts."""
    from playwright.sync_api import expect
    ui = page.locator(".edesk")
    ui.locator(".cards").wait_for(timeout=90000)
    form = ui.locator("form")
    submit = form.locator("[type=submit]")

    def credit(index, total):
        ui.locator(".credit-start").click()
        take = form.locator("[name=take]").nth(index)
        form.locator("[name=reason]").fill("Phase 10 partial return")
        expect(submit).to_be_disabled()
        take.fill("1")
        expect(form.locator(".tools").first).to_contain_text(total)
        submit.click()
        expect(ui.locator("h2")).to_have_text(re.compile("^CN-"), timeout=12000)
        expect(ui.locator(".facts")).to_contain_text(total)
        expect(ui.locator("tbody tr")).to_have_count(1)
        print("PASS", ui.locator("h2").inner_text(), total, flush=True)

    for title, ref in [("ใบขาย", "LAB-P8-SALE"), ("ใบซื้อ", "LAB-P8-BILL")]:
        ui.locator(f"aside button[title='{title}']").click()
        ui.locator("tbody").get_by_text(ref, exact=True).click()
        credit(0, "3,466.80")

    ui.locator("aside button[title='ใบขาย']").click()
    ui.locator("header .primary").click()
    form.locator("[name=ref]").fill("LAB-P10-MULTI")
    form.locator("[name=party]").select_option(index=1)
    form.locator(".refresh").click()
    expect(form.locator("[name=product]")).to_have_count(2)
    for i, sku in enumerate(["01-INTL-P3-750", "02-GIGA-6VX7"]):
        product = form.locator("[name=product]").nth(i)
        product.select_option(value=product.locator("option").filter(has_text=sku).get_attribute("value"))
        form.locator("[name=qty]").nth(i).fill("2")
        form.locator("[name=price]").nth(i).fill(str([8000, 3000][i]))
        form.locator("[name=discount]").nth(i).fill("5")
    submit.click()
    ui.locator(".transfer-start").click()
    form.locator("[name=warehouse]").select_option("EX01")
    submit.click()
    expect(ui.locator(".transfer-done")).to_contain_text("EX01")
    credit(1, "3,049.50")
    ui.locator("aside button[title='ใบลดหนี้']").click()
    expect(ui.locator("tbody tr")).to_have_count(3)


def check_credit_records(env):
    """Verify committed examples, then return all outstanding quantities without committing."""
    from odoo.exceptions import UserError
    from pathlib import Path
    from odoo.addons.express_bridge.reader import rows

    assert env.cr.dbname == "express_bridge_lab_p10"
    bridge = env["express.bridge"]
    model = env["account.move"]
    expected = {
        "LAB-P8-SALE": ("out_refund", 3240, 226.80, 3466.80, "EX01", "01-INTL-CL-600"),
        "LAB-P8-BILL": ("in_refund", 3240, 226.80, 3466.80, "EX02", "01-INTL-CL-600"),
        "LAB-P10-MULTI": ("out_refund", 2850, 199.50, 3049.50, "EX01", "02-GIGA-6VX7"),
    }
    credits = model.search([("move_type", "in", ["in_refund", "out_refund"])])
    assert len(credits) == 3 and model.search_count([]) == 23
    assert not model.search_count([("state", "!=", "draft")])
    for c in credits:
        doc = c.reversed_entry_id
        r = c.express_return_id
        line, = c.invoice_line_ids
        assert line.express_source_line_id.move_id == doc and line.quantity == 1
        assert r.state == "done" and r.return_id == doc.express_stock_picking_id
        assert r.move_ids.quantity == 1 and r.move_ids.product_id == line.product_id
        assert (c.move_type, c.amount_untaxed, c.amount_tax, c.amount_total,
                r.picking_type_id.warehouse_id.code, line.product_id.default_code) == expected[doc.ref]
    assert not env["stock.valuation.layer"].search_count([("account_move_id", "!=", False)])
    locations = {w.code: w.lot_stock_id for w in env["stock.warehouse"].search([])}
    folder = Path(env["ir.config_parameter"].get_param("express_bridge.folder"))
    changes = {("EX01", "01-INTL-CL-600"): -1, ("EX02", "01-INTL-CL-600"): 2,
               ("EX01", "01-INTL-P3-750"): -2, ("EX01", "02-GIGA-6VX7"): -1}

    def compare_stock(deltas):
        count = 0
        for row in rows(folder / "STLOC.DBF"):
            sku = row["STKCOD"]
            p = env.ref("express_test.stmas_" + sku.hex()).product_variant_id
            wh = "EX" + row["LOCCOD"].decode()
            qty = p.with_context(location=locations[wh].id).qty_available
            assert qty == row["LOCBAL"] + deltas.get((wh, p.default_code), 0)
            count += 1
        assert count == 50

    compare_stock(changes)

    def reject(*args):
        try:
            with env.cr.savepoint():
                bridge.desktop_credit(*args)
                raise AssertionError("Unexpected credit accepted")
        except UserError:
            pass

    class RollbackTest(Exception):
        pass

    try:
        with env.cr.savepoint():
            for c in credits.sorted("id"):
                d = c.reversed_entry_id
                v = d.write_date.isoformat()
                items = []
                for line in d.invoice_line_ids:
                    qty = line.quantity - (1 if line == c.invoice_line_ids.express_source_line_id else 0)
                    items.append(dict(id=line.id, qty=qty))
                reject(d.id, v, [dict(items[-1], qty=items[-1]["qty"] + 1)], "Excess")
                reject(d.id, v, [items[0], items[0]], "Duplicate")
                new = model.browse(bridge.desktop_credit(d.id, v, items, "Finish return"))
                assert round(c.amount_total + new.amount_total, 2) == d.amount_total
                reject(d.id, v, items, "Stale version")
                reject(d.id, d.write_date.isoformat(), items, "Already credited")
            compare_stock({})
            for row in rows(folder / "STMAS.DBF"):
                p = env.ref("express_test.stmas_" + row["STKCOD"].hex()).product_variant_id
                if p.is_storable:
                    assert round(p.value_svl, 2) == round(row["TOTVAL"], 2)
            assert not model.search_count([("state", "!=", "draft")])
            raise RollbackTest()
    except RollbackTest:
        pass
    compare_stock(changes)
    assert model.search_count([]) == 23
    print("PASS partial credits, repeat protection, full reconciliation and rollback")
