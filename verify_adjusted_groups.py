"""Browser run for a fresh Bank adjustment copy with the two internal lab users."""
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
                    d.accept("Bank adjustment " + role + " review")
                else:
                    print(d.message[:400])
                    d.dismiss()
            p.on("dialog", dialog)
            p.goto("http://127.0.0.1:8097/odoo/express-desktop", timeout=90000)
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

        if not os.getenv("BANK_RESUME"):
            for key, amount in [("A", "1000"), ("B", "2000")]:
                menu(maker, "เงินสดและธนาคาร")
                form = maker.locator(".treasury form")
                form.locator("[name=op]").select_option("transfer")
                form.locator("[name=day]").fill("2026-12-23")
                form.locator("[name=ref]").fill(ref + key)
                form.locator("[name=amount]").fill(amount)
                form.locator("button").click()
                decide()
            for bank, entries in [("BNK1",[("X",-1010),("Y",-2010)]),("BNK2",[("A",1000),("B",2000)])]:
                page = area()
                page.locator("select").first.select_option(bank)
                data = "date,reference,amount\n" + "".join(f"2026-12-{22 if k == 'X' else 23},{ref}{k},{n}\n" for k,n in entries)
                page.locator("input[type=file]").set_input_files(dict(name="group.csv", mimeType="text/csv", buffer=data.encode()))
                page.get_by_text("ส่งตรวจ Statement").click()
                decide()

        def adjust(rows, fee, earned="", paid=""):
            for r in rows:
                r.locator("input[type=checkbox]").check()
            panel = maker.locator(".bank-charges")
            expect(panel).to_contain_text("2026-12-23")
            for name, value in [("fee", fee), ("earned", earned), ("paid", paid)]:
                panel.locator(f"[name={name}]").fill(value)
            panel.locator("[name=paid]").blur()
            expect(panel).to_contain_text("คงต่าง 0.00")
            panel.get_by_text("ส่งตรวจส่วนต่าง").click()
            decide()

        def reduce(whole, reject=False):
            page = area()
            row(page,"Y","BNK1").get_by_text("ย้อนบางส่วน",exact=True).click()
            panel = page.locator(".partial-review")
            submit = panel.get_by_text("ส่งย้อนบางส่วน")
            for key, value in ([("X","1010"),("A","1000")] if whole else [("Y","303"),("B","300")]):
                part = panel.locator(".partial-columns label").filter(has_text=ref+key)
                if whole:
                    part.get_by_text("เต็มยอด").click()
                else:
                    part.locator("input.cut").fill(value)
            expect(submit).to_be_disabled()
            panel.locator("[name=fee]").fill("10" if whole else "3")
            panel.locator("[name=fee]").blur()
            expect(panel).to_contain_text("ผลต่าง 0.00")
            expect(submit).to_be_enabled()
            submit.click()
            expect(maker.locator("body")).to_contain_text("คงไว้ Statement")
            decide("ปฏิเสธ" if reject else "อนุมัติ")

        step = int(os.getenv("RESUME_STEP", "0"))
        if step < 1:
            page = area()
            adjust([row(page,k,"BNK1") for k in ("X","Y","A","B")],"18","3","5")
        if step < 2:
            reduce(False, True)
            reduce(False)
        if step < 3:
            reduce(True)
        page = area()
        expect(row(page,"Y","BNK1")).to_contain_text("1,707.00")
        expect(row(page,"Y","BNK1")).to_contain_text("ค่าธรรมเนียมธนาคาร -5.00")
        reopened = page.locator("tr").filter(has_text=ref).filter(has=maker.locator("input[type=checkbox]"))
        expect(reopened).to_have_count(4)
        adjust(reopened.all(),"13")
        menu(maker,"Audit Log")
        expect(maker.locator("body")).to_contain_text("ย้อนบางส่วนพร้อมส่วนต่าง")
        menu(maker,"กระแสเงินสด")
        expect(maker.locator(".treasury .facts")).to_contain_text("19,437.85")
        print("Mixed many-to-many, reject, partial amount, whole rows, rematch and cash OK")
        browser.close()


if __name__ == "__main__":
    run()
