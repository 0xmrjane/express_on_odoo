def check_blocked_void(env):
    """Run before the browser test. The reservation is always rolled back."""
    from odoo.exceptions import UserError
    assert env.cr.dbname == "express_bridge_lab_p11"
    bridge = env["express.bridge"]
    credit = env["account.move"].search([("ref", "=", "CN-22-01")])
    assert credit.state == "draft"
    version = credit.write_date.isoformat()
    product = credit.invoice_line_ids.product_id
    location = credit.express_return_id.location_dest_id
    quant = env["stock.quant"]
    available = quant._get_available_quantity(product, location)
    assert available == 13

    class Undo(Exception):
        pass

    try:
        with env.cr.savepoint():
            quant._update_reserved_quantity(product, location, available)
            for token, reason, error in [
                (version, " ", "reason"), ("stale", "Test", "Review"),
                (version, "Test", "Insufficient stock")]:
                try:
                    bridge.desktop_void_credit(credit.id, token, reason)
                except UserError as exc:
                    assert error in str(exc), exc
                else:
                    raise AssertionError("Invalid cancellation accepted")
                assert credit.state == "draft" and not credit.express_void_id
            raise Undo()
    except Undo:
        pass
    assert quant._get_available_quantity(product, location) == available
    print("PASS empty reason, stale request and unavailable stock")


def check_void_ui(page):
    """Cancel the three Phase 10 examples on the isolated copy."""
    from playwright.sync_api import expect
    ui = page.locator(".edesk")
    ui.locator(".cards").wait_for(timeout=90000)
    for code, wh, direction, ref, total in [
        ("CN-30-01", "EX01", "จ่ายสินค้าออกจาก", "LAB-P10-MULTI", "22,363.00"),
        ("CN-23-01", "EX02", "รับสินค้ากลับเข้า", "LAB-P8-BILL", "10,400.40"),
        ("CN-22-01", "EX01", "จ่ายสินค้าออกจาก", "LAB-P8-SALE", "6,933.60"),
    ]:
        ui.locator("aside button[title='ใบลดหนี้']").click()
        ui.locator("tbody").get_by_text(code, exact=True).click()
        ui.locator(".void-credit").click()
        form = ui.locator("form")
        expect(form.locator(".notice")).to_contain_text(direction)
        expect(form.locator(".notice")).to_contain_text(wh)
        expect(form.locator("[type=submit]")).to_be_disabled()
        form.get_by_text("กลับ", exact=True).click()
        ui.locator(".void-credit").click()
        form.locator("[name=reason]").fill("Phase 11 test " + code)
        form.locator("[type=submit]").click()
        expect(ui.locator(".void-done")).to_contain_text(wh, timeout=12000)
        expect(ui.locator(".cancelled-reason")).to_contain_text(code)
        expect(ui.locator(".void-credit")).to_have_count(0)
        title = "ใบซื้อ" if wh == "EX02" else "ใบขาย"
        ui.locator(f"aside button[title='{title}']").click()
        ui.locator("tbody").get_by_text(ref, exact=True).click()
        expect(ui.locator(".facts")).to_contain_text(total)
        expect(ui.locator(".credit-summary")).to_have_count(0)
        ui.locator(".credit-start").click()
        expect(form.locator("tbody tr td:nth-child(3)").first).to_have_text("0")
        form.get_by_text("กลับ", exact=True).click()
        print("PASS", code, ref, total, flush=True)
    ui.locator("aside button[title='ใบลดหนี้']").click()
    expect(ui.locator("tbody tr")).to_have_count(0)
    ui.locator("aside button[title='รายการยกเลิก']").click()
    expect(ui.locator("tbody tr")).to_have_count(3)


def check_void_records(env):
    """Rebuild the pre-credit balances from the snapshot and original pickings."""
    from collections import defaultdict
    from pathlib import Path
    from odoo.exceptions import UserError
    from odoo.addons.express_bridge.reader import rows

    assert env.cr.dbname == "express_bridge_lab_p11"
    folder = Path(env["ir.config_parameter"].get_param("express_bridge.folder"))
    bridge = env["express.bridge"]
    model = env["account.move"]
    assert model.search_count([]) == 23 and model.search_count([("state", "=", "draft")]) == 20
    assert not model.search_count([("state", "=", "posted")])
    assert not env["stock.valuation.layer"].search_count([("account_move_id", "!=", False)])
    expected = {"LAB-P8-SALE": 6933.60, "LAB-P8-BILL": 10400.40, "LAB-P10-MULTI": 22363.00}
    credits = model.search([("move_type", "in", ["in_refund", "out_refund"])])
    assert len(credits) == 3 and not bridge.desktop_data()["credits"]
    changes = defaultdict(float)
    values = defaultdict(float)
    for doc in credits.reversed_entry_id:
        assert doc.state == "draft" and doc.amount_total == expected.pop(doc.ref)
        assert doc.express_credit_count == 0
        picking = doc.express_stock_picking_id
        for move in picking.move_ids:
            for layer in move.stock_valuation_layer_ids:
                changes[picking.picking_type_id.warehouse_id.code, move.product_id.id] += layer.quantity
                values[move.product_id.id] += layer.value
    assert not expected
    locations = {w.code: w.lot_stock_id for w in env["stock.warehouse"].search([])}
    pairs = set()
    for row in rows(folder / "STLOC.DBF"):
        product = env.ref("express_test.stmas_" + row["STKCOD"].hex()).product_variant_id
        wh = "EX" + row["LOCCOD"].decode()
        key = (wh, product.id)
        assert product.with_context(location=locations[wh].id).qty_available == row["LOCBAL"] + changes[key]
        pairs.add(key)
    assert len(pairs) == 50
    for row in rows(folder / "STMAS.DBF"):
        product = env.ref("express_test.stmas_" + row["STKCOD"].hex()).product_variant_id
        if product.is_storable:
            assert round(product.value_svl, 2) == round(row["TOTVAL"] + values[product.id], 2)
    assert round(sum(env["stock.valuation.layer"].search([]).mapped("value")), 2) == 403121.24

    class Undo(Exception):
        pass

    for credit in credits:
        void = credit.express_void_id
        assert credit.state == "cancel" and void.state == "done"
        assert void.return_id == credit.express_return_id
        assert void.location_id == credit.express_return_id.location_dest_id
        assert void.location_dest_id == credit.express_return_id.location_id
        try:
            bridge.desktop_void_credit(credit.id, credit.write_date.isoformat(), "Repeat")
        except UserError:
            pass
        else:
            raise AssertionError("Duplicate cancellation accepted")
        try:
            with env.cr.savepoint():
                doc = credit.reversed_entry_id
                items = [{"id": l.express_source_line_id.id, "qty": l.quantity}
                         for l in credit.invoice_line_ids]
                new = model.browse(bridge.desktop_credit(doc.id, doc.write_date.isoformat(), items, "Reissue"))
                assert new.ref != credit.ref and new.amount_total == credit.amount_total
                assert doc.express_credit_count == 1
                raise Undo()
        except Undo:
            pass
    assert model.search_count([]) == 23
    print("PASS 50 balances, stock values, source amounts, repeated cancellation and reissue")


def check_out_of_order(env):
    """Keep the final cent correct when replacing the first of two equal credits."""
    assert env.cr.dbname == "express_bridge_lab_p11"
    bridge = env["express.bridge"]
    model = env["account.move"]
    source = model.search([("ref", "=", "LAB-P8-SALE")])
    product = source.invoice_line_ids.product_id
    start = product.value_svl

    def issue():
        items = [{"id": source.invoice_line_ids.id, "qty": 1}]
        return model.browse(bridge.desktop_credit(source.id, source.write_date.isoformat(), items, "Slice"))

    def cancel(credit):
        bridge.desktop_void_credit(credit.id, credit.write_date.isoformat(), "Replace slice")

    class Undo(Exception):
        pass

    try:
        with env.cr.savepoint():
            first, second = issue(), issue()
            full = product.value_svl
            assert round(full - start, 2) == 6771.43
            cancel(first)
            assert source.express_credit_count == 1
            replacement = issue()
            assert product.value_svl == full
            assert second.amount_total + replacement.amount_total == source.amount_total
            cancel(second)
            cancel(replacement)
            assert product.value_svl == start and source.express_credit_count == 0
            raise Undo()
    except Undo:
        pass
    print("PASS out-of-order replacement to the cent")
