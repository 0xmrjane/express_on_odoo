from playwright.sync_api import expect


def check_editor(page, prefix):
    """Use a fresh prefix in the isolated THB lab. Leaves two clearly marked drafts."""
    ui = page.locator(".edesk")
    ui.locator(".cards").wait_for(timeout=90000)
    for index, suffix in [(2, "SALE"), (3, "BILL")]:
        ref = f"{prefix}-{suffix}"
        ui.locator("aside button").nth(index).click()
        ui.locator("header .primary").click()
        f = ui.locator("form")
        f.locator("[name=ref]").fill(ref)
        f.locator("[name=party]").select_option(index=1)
        f.locator("[name=product]").select_option(index=1)
        f.locator("[name=price]").fill("100")
        f.locator("[name=qty]").fill("2")
        f.locator("[name=discount]").fill("10")
        f.locator("[type=submit]").click()
        expect(ui.locator(".facts")).to_contain_text("192.60")
        ui.locator("header .primary").click()
        expect(f.locator("[name=ref]")).to_have_value(ref)
        expect(f.locator("[name=qty]")).to_have_value("2")
        f.locator("[name=qty]").fill("3")
        f.locator(".refresh").click()
        expect(f.locator("[name=product]")).to_have_count(2)
        f.locator("[name=product]").last.select_option(index=2)
        f.locator("[name=price]").last.fill("30")
        f.locator("[type=submit]").click()
        expect(ui.locator(".facts")).to_contain_text("321.00")
        expect(ui.locator("tbody tr")).to_have_count(2)
        ui.locator("header .primary").click()
        f.locator("[name=price]").first.fill("99")
        f.get_by_text("ยกเลิก").click()
        expect(ui.locator(".facts")).to_contain_text("321.00")
        print("PASS", ref, flush=True)
