"""Browser run for a fresh Phase 20 copy with the three internal lab users."""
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
            p.goto("http://127.0.0.1:8091/odoo/express-desktop", timeout=90000)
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

        for op, ref, amount, bill in [
            ("fund","F20","1000",""), ("expense","E20","120",""),
            ("return_cash","C20","80",""), ("receive","R20","5000","m2"),
            ("pay","P20","1000","m13"), ("transfer","T20","1500",""),
        ]:
            menu(maker,"เงินสดและธนาคาร")
            form = maker.locator(".treasury form")
            form.locator("select[name=op]").select_option(op)
            form.locator("[name=day]").fill("2026-12-23")
            form.locator("[name=ref]").fill(ref)
            form.locator("[name=amount]").fill(amount)
            if bill:
                form.locator("[name=bill]").select_option(bill)
            form.locator("button").click()
            decide()

        book = Workbook()
        book.active.append(["date","reference","amount"])
        book.active.append(["2026-12-23","T20",1500])
        stream = BytesIO()
        book.save(stream)
        csv = b"date,reference,amount\n2026-12-23,R20,5000\n2026-12-23,P20,-1000\n2026-12-23,T20,-1500\n"
        for bank, name, buf in [("BNK1","a.csv",csv),("BNK2","b.xlsx",stream.getvalue())]:
            menu(maker,"กระทบยอดธนาคาร")
            area = maker.locator(".treasury")
            area.locator("select").select_option(bank)
            area.locator("input").set_input_files(dict(name=name,mimeType="application/octet-stream",buffer=buf))
            area.get_by_text("ส่งตรวจ Statement").click()
            decide()
        menu(maker,"กระทบยอดธนาคาร")
        expect(maker.locator(".treasury").get_by_text("ตรงกัน",exact=True)).to_have_count(4)
        maker.locator(".treasury input").set_input_files(dict(name="again.csv",mimeType="text/csv",buffer=csv))
        expect(maker.locator(".treasury .neg")).to_contain_text("ซ้ำ")
        menu(maker,"กระแสเงินสด")
        for v in ("20,679.75","5,119.90","15,559.85"):
            expect(maker.locator(".treasury .facts")).to_contain_text(v)
        print("Cash, imports, duplicates and dashboard OK")


if __name__ == "__main__":
    run()
