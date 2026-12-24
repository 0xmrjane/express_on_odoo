"""Browser run for a fresh Order copy with the two internal lab users."""
import os


def run():
    from playwright.sync_api import expect, sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge")
        def login(role):
            p = browser.new_page(viewport={"width": 1500, "height": 950})
            p.set_default_timeout(10000)
            p.on("pageerror", lambda err: print(str(err)[:300]))
            def dialog(d):
                if d.type == "confirm":
                    d.accept()
                elif d.type == "prompt":
                    d.accept("Order " + role + " review")
                else:
                    print(d.message[:400])
                    d.dismiss()
            p.on("dialog", dialog)
            p.goto("http://127.0.0.1:8100/odoo/express-desktop", timeout=90000)
            p.fill("#login", "lab19_" + role)
            p.fill("#password", os.environ[role.upper()])
            p.locator("button[type=submit]").first.click(timeout=90000)
            p.locator(".cards").wait_for(timeout=90000)
            print(role, "logged in")
            return p

        def menu(p, name):
            p.locator(f'aside [title="{name}"]').click()
            expect(p.locator("header h2")).to_have_text(name)

        def decide(code, label="อนุมัติ"):
            expect(maker.locator("header h2")).to_have_text("รออนุมัติ")
            checker.reload()
            menu(checker, "รออนุมัติ")
            approval = checker.locator("tbody tr").filter(has_text=code)
            expect(approval).to_have_count(1)
            expect(approval).to_contain_text("192.60")
            approval.get_by_role("button", name=label, exact=True).click()
            expect(checker.locator("header h2")).to_have_text("Audit Log")
            print(label, "review completed")
            maker.reload()
            maker.locator(".cards").wait_for()

        maker = login("maker")
        checker = login("checker")
        for title in ("ใบเสนอราคา", "ใบสั่งซื้อ", "ใบสั่งขาย"):
            menu(maker, title)
            box = maker.locator(".orders")
            previous = box.locator("tr[data-code]").count()
            box.get_by_text("+ สร้าง" + title).click()
            box.locator("[name=partner]").select_option(index=1)
            box.locator("[name=wh]").select_option("EX02")
            product = box.locator("[name=product]")
            product.select_option(value=product.locator("option").filter(
                has_text="01-INTL-P3-750").first.get_attribute("value"))
            for field, value in [("qty","2"), ("price","100"), ("discount","10")]:
                box.locator(f"[name={field}]").fill(value)
            box.get_by_text("บันทึกร่าง").click()
            expect(box.locator("tr[data-code]")).to_have_count(previous + 1)
            row = box.locator("tbody tr[data-code]").first
            expect(row).to_contain_text("192.60")
            expect(row).to_contain_text("ร่าง")
            code = row.get_attribute("data-code")
            row.locator("summary").click()
            expect(row).to_contain_text("180.00")
            row.locator("button.primary").click()
            decide(code)
            menu(maker, "ใบสั่งซื้อ" if title == "ใบสั่งซื้อ" else "ใบสั่งขาย")
            final = box.locator(f'[data-code="{code}"]')
            expect(final).to_contain_text("ยืนยันแล้ว")
            expect(final).to_contain_text("EX02/IN/" if title == "ใบสั่งซื้อ" else "EX02/OUT/")
            print("PASS", title, code)
        browser.close()


if __name__ == "__main__":
    run()
