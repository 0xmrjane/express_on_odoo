"""Browser run for a fresh Phase 21 copy with the two internal lab users."""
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
                if d.type == "prompt":
                    d.accept("Lab " + role + " review")
                else:
                    print(d.message[:400])
                    d.dismiss()
            p.on("dialog", dialog)
            p.goto("http://127.0.0.1:8092/odoo/express-desktop", timeout=90000)
            p.fill("#login", "lab19_" + role)
            p.fill("#password", os.environ[role.upper()])
            p.locator("button[type=submit]").first.click(timeout=90000)
            p.locator(".cards").wait_for(timeout=90000)
            print(role, "logged in")
            return p

        def menu(p, name):
            p.locator(f'aside [title="{name}"]').click()
            expect(p.locator("header h2")).to_have_text(name)

        def decide(label="อนุมัติ"):
            expect(maker.locator("header h2")).to_have_text("รออนุมัติ")
            checker.reload()
            menu(checker, "รออนุมัติ")
            checker.get_by_role("button", name=label, exact=True).first.click()
            expect(checker.locator("header h2")).to_have_text("Audit Log")
            print(label, "review completed")
            maker.reload()
            maker.locator(".cards").wait_for()

        maker = login("maker")
        checker = login("checker")
        from io import BytesIO
        from openpyxl import Workbook

        ref = os.getenv("BANK_TEST_REF", "TEST21")
        if not os.getenv("BANK_RESUME"):
            menu(maker, "เงินสดและธนาคาร")
            form = maker.locator(".treasury form")
            form.locator("[name=op]").select_option("transfer")
            form.locator("[name=day]").fill("2026-12-23")
            form.locator("[name=ref]").fill(ref)
            form.locator("[name=amount]").fill("123.45")
            form.locator("button").click()
            decide()

            book = Workbook()
            book.active.append(["รายงานบัญชี"])
            book.active.append(["วันที่ทำรายการ", "เลขที่อ้างอิง", "ถอนเงิน", "ฝากเงิน", "ยอดคงเหลือ"])
            book.active.append(["23/12/26", ref, None, 123.46, 3123.46])
            stream = BytesIO()
            book.save(stream)
            csv = f"วัน/เวลา,เลขอ้างอิง,ยอดถอน,ยอดฝาก\n22/12/2569 09:30,B-{ref},123.45,-\n".encode("cp874")
            for bank, name, buf in [("BNK1","a.csv",csv),("BNK2","b.xlsx",stream.getvalue())]:
                menu(maker,"กระทบยอดธนาคาร")
                area = maker.locator(".treasury")
                area.locator("select").first.select_option(bank)
                area.locator("[name=source]").select_option("SCB" if bank == "BNK1" else "KBANK")
                area.locator("input[type=file]").set_input_files(dict(name=name,mimeType="application/octet-stream",buffer=buf))
                area.get_by_text("ส่งตรวจ Statement").click(timeout=15000)
                decide()

        def inspect(bank):
            menu(maker,"กระทบยอดธนาคาร")
            row = maker.locator(".treasury tr").filter(has_text=ref).filter(has_text=bank).filter(has_text="รอตรวจ")
            row.get_by_role("button").click()
            return maker.locator(".bank-review")

        panel = inspect("BNK1")
        expect(panel.locator("select")).to_have_value("")
        option = panel.locator("option").filter(has_text=ref)
        expect(option).to_have_count(1)
        panel.locator("select").select_option(value=option.get_attribute("value"))
        panel.get_by_text("ส่งยืนยันคู่").click()
        decide()
        panel = inspect("BNK2")
        expect(panel).to_contain_text("ไม่พบยอดตรงกัน")
        panel.locator("input[type=number]").fill("123.45")
        panel.get_by_text("ส่งแก้ไข").click()
        decide()
        menu(maker,"กระทบยอดธนาคาร")
        matched = maker.locator(".treasury tr").filter(has_text=ref).filter(has_text="ตรงกัน")
        expect(matched).to_have_count(2)
        expect(matched.locator("button")).to_have_count(0)
        print("Thai import, pair, correction, matched lock OK")
        browser.close()


if __name__ == "__main__":
    run()
