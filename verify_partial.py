"""Browser run for a fresh Phase 23 copy with the two internal lab users."""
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
                    d.accept("Phase 23 " + role + " review")
                else:
                    print(d.message[:400])
                    d.dismiss()
            p.on("dialog", dialog)
            p.goto("http://127.0.0.1:8094/odoo/express-desktop", timeout=90000)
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
        ref = os.environ["BANK_TEST_REF"]
        title = "กระทบยอดธนาคาร"

        def area():
            menu(maker, title)
            return maker.locator(".treasury")

        def row(page, key, bank):
            return page.locator("tr").filter(has=maker.get_by_text(ref + key, exact=True)).filter(has_text=bank)

        def group(keys, bank):
            page = area()
            submit = page.get_by_text("ส่งจับคู่กลุ่ม", exact=True)
            for key in keys:
                expect(submit).to_be_disabled()
                row(page, key, bank).locator("input[type=checkbox]").check()
            expect(submit).to_be_enabled()
            submit.click()
            decide()
            print("matched", keys, bank)

        if not os.getenv("BANK_RESUME"):
            for key, amount in [("A", "100"), ("B", "200")]:
                menu(maker, "เงินสดและธนาคาร")
                form = maker.locator(".treasury form")
                form.locator("[name=op]").select_option("transfer")
                form.locator("[name=day]").fill("2026-12-23")
                form.locator("[name=ref]").fill(ref + key)
                form.locator("[name=amount]").fill(amount)
                form.locator("button").click()
                decide()
            for bank, entries in [("BNK1",[("X",-30),("Y",-70),("Z",-50),("W",-150)]),("BNK2",[("A",100),("B",200)])]:
                page = area()
                page.locator("select").first.select_option(bank)
                data = "date,reference,amount\n" + "".join(f"2026-12-23,{ref}{k},{n}\n" for k,n in entries)
                page.locator("input[type=file]").set_input_files(dict(name="group.csv", mimeType="text/csv", buffer=data.encode()))
                page.get_by_text("ส่งตรวจ Statement").click()
                decide()

        bank = "BNK1"
        keys = ["X","Y","Z","W","A","B"]
        if not os.getenv("PARTIAL_RESUME"):
            group(keys, bank)
        for reject in (True, False):
            page = area()
            row(page,"X",bank).get_by_text("ย้อนบางส่วน", exact=True).click()
            panel = page.locator(".partial-review")
            submit = panel.get_by_text("ส่งย้อนบางส่วน")
            for key in ["X","A","Y"]:
                expect(submit).to_be_disabled()
                panel.locator("label").filter(has_text=ref+key).locator("input").check()
            expect(panel).to_contain_text("200.00")
            expect(submit).to_be_enabled()
            submit.click()
            expect(maker.locator("body")).to_contain_text("เอกสารคงไว้")
            decide("ปฏิเสธ" if reject else "อนุมัติ")
        page = area()
        for key in ["Z","W"]:
            expect(row(page,key,bank)).to_contain_text("ตรงกัน")
            expect(row(page,key,bank)).to_contain_text(ref+"B")
        for key in ["X","Y","A"]:
            expect(row(page,key,bank).locator("input[type=checkbox]")).to_have_count(1)
        maker.reload()
        maker.locator(".cards").wait_for()
        group(["X","Y","A"],bank)
        menu(maker,"Audit Log")
        expect(maker.locator("body")).to_contain_text("ย้อนบางส่วน")
        expect(maker.locator("body")).to_contain_text("REV ")
        menu(maker,"กระแสเงินสด")
        expect(maker.locator(".treasury .facts")).to_contain_text("19,439.85")
        print("Many-to-many, partial reject, approve, retained rows and rematch OK")
        browser.close()


if __name__ == "__main__":
    run()
