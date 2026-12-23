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
            p.goto("http://127.0.0.1:8096/odoo/express-desktop", timeout=90000)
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
            for key, amount in [("T", "1000")]:
                menu(maker, "เงินสดและธนาคาร")
                form = maker.locator(".treasury form")
                form.locator("[name=op]").select_option("transfer")
                form.locator("[name=day]").fill("2026-12-23")
                form.locator("[name=ref]").fill(ref + key)
                form.locator("[name=amount]").fill(amount)
                form.locator("button").click()
                decide()
            for bank, entries in [("BNK1",[("OUT",-1010),("COST",-5)]),("BNK2",[("IN",1025),("MIX",8)])]:
                page = area()
                page.locator("select").first.select_option(bank)
                data = "date,reference,amount\n" + "".join(f"2026-12-23,{ref}{k},{n}\n" for k,n in entries)
                page.locator("input[type=file]").set_input_files(dict(name="group.csv", mimeType="text/csv", buffer=data.encode()))
                page.get_by_text("ส่งตรวจ Statement").click()
                decide()

        def submit(bank, key, label=None, book=False, reject=False):
            page = area()
            for k in ([key, "T"] if book else [key]):
                row(page, k, bank).locator("input[type=checkbox]").check()
            form = page.locator(".bank-charges")
            button = form.get_by_text("ส่งตรวจส่วนต่าง")
            expect(button).to_be_disabled()
            if label:
                form.get_by_role("button",name=label,exact=True).click()
            else:
                form.locator("[name=earned]").fill("10")
                expect(button).to_be_disabled()
                form.locator("[name=fee]").fill("2")
            expect(button).to_be_enabled()
            button.click()
            expect(maker.locator("body")).to_contain_text("ส่วนต่าง")
            decide("ปฏิเสธ" if reject else "อนุมัติ")
            print("Reviewed", key)

        if not os.getenv("UNDO_RESUME"):
            submit("BNK1","OUT","ค่าธรรมเนียม",True,True)
            submit("BNK1","OUT","ค่าธรรมเนียม",True)
            submit("BNK2","IN","ดอกเบี้ยรับ",True)
            submit("BNK1","COST","ดอกเบี้ยจ่าย")
            submit("BNK2","MIX")
        row(area(),"OUT","BNK1").get_by_text("ย้อนกระทบยอด",exact=True).click()
        decide()
        submit("BNK1","OUT","ค่าธรรมเนียม",True)
        page = area()
        for k, b, text in [("OUT","BNK1","ค่าธรรมเนียม"),("COST","BNK1","ดอกเบี้ยจ่าย"),
                           ("IN","BNK2","ดอกเบี้ยรับ"),("MIX","BNK2","ค่าธรรมเนียม")]:
            expect(row(page,k,b)).to_contain_text(text)
        menu(maker,"Audit Log")
        expect(maker.locator("body")).to_contain_text("ย้อนส่วนต่างและกระทบยอด")
        menu(maker,"กระแสเงินสด")
        expect(maker.locator(".treasury .facts")).to_contain_text("19,457.85")
        print("Fees, interest, rejection, mixed posting, reversal, rematch and cash OK")
        browser.close()


if __name__ == "__main__":
    run()
