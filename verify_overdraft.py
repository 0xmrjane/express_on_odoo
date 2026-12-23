"""Browser run for a fresh Overdraft copy with the two internal lab users."""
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
                    d.accept("Overdraft " + role + " review")
                else:
                    print(d.message[:400])
                    d.dismiss()
            p.on("dialog", dialog)
            p.goto("http://127.0.0.1:8098/odoo/express-desktop", timeout=90000)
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
        def cash():
            menu(maker, "เงินสดและธนาคาร")
            return maker.locator(".treasury")

        def status(bank="BNK1"):
            return maker.locator(f".od-panel tr[data-bank='{bank}']")

        def limit(value, reject=False):
            area = cash()
            area.locator("[name=odLimit]").fill(value)
            area.get_by_text("ส่งปรับวงเงิน OD").click()
            expect(maker.locator("body")).to_contain_text("ปรับวงเงิน OD")
            decide("ปฏิเสธ" if reject else "อนุมัติ")

        def request(op, amount, key):
            page = cash()
            form = page.locator("form")
            form.locator("[name=op]").select_option(op)
            form.locator("[name=ref]").fill(ref + key)
            form.locator("[name=day]").fill("2026-12-23")
            if op == "pay":
                form.locator("[name=bill]").select_option("m13")
            field = form.locator("[name=amount]")
            send = form.get_by_text("ส่งคำขอ")
            field.fill(str((1000 if op == "transfer" else 200) + 0.01))
            expect(send).to_be_disabled()
            expect(page.locator(".od-preview")).to_contain_text("เกินวงเงิน")
            field.fill(amount)
            expect(send).to_be_enabled()
            expect(page.locator(".od-preview")).to_contain_text("80%" if op == "transfer" else "พร้อมใช้หมด")
            send.click()
            expect(maker.locator("header h2")).to_have_text("รออนุมัติ")
            menu(maker,"เงินสดและธนาคาร")
            expect(status().locator("td").nth(3)).to_have_text("800.00" if op == "transfer" else "200.00")
            menu(maker,"รออนุมัติ")
            decide()

        step = int(os.getenv("RESUME_STEP","0"))
        if step < 1:
            cash()
            expect(status()).to_contain_text("เกินวงเงิน OD 5.35")
            expect(status("BNK2")).to_contain_text("8,003.35")
            limit("1005.35", True)
            cash()
            expect(status().locator("td").nth(2)).to_have_text("0.00")
            limit("1005.35")
        if step < 2:
            cash()
            expect(status().locator("td").nth(5)).to_have_text("1,000.00")
            request("transfer","800","T")
        if step < 3:
            cash()
            expect(status().locator("td").nth(4)).to_have_text("800.00")
            expect(status("BNK2").locator("td").nth(5)).to_have_text("8,003.35")
            request("pay","200","P")
        cash()
        expect(status().locator("td").nth(5)).to_have_text("0.00")
        expect(status().locator("td").nth(4)).to_have_text("1,000.00")
        for bank, entries in [("BNK1",[("T",-800),("P",-200)]),("BNK2",[("T",800)])]:
            menu(maker,"กระทบยอดธนาคาร")
            area = maker.locator(".treasury")
            area.locator("select").first.select_option(bank)
            data = "date,reference,amount\n" + "".join(f"2026-12-23,{ref}{k},{n}\n" for k,n in entries)
            area.locator("input[type=file]").set_input_files(dict(name="od.csv", mimeType="text/csv", buffer=data.encode()))
            area.get_by_text("ส่งตรวจ Statement").click()
            decide()
        cash()
        expect(status().locator("td").nth(1)).to_have_text("-1,005.35")
        expect(status().locator("td").nth(4)).to_have_text("0.00")
        expect(status().locator("td").nth(5)).to_have_text("0.00")
        expect(status("BNK2").locator("td").nth(5)).to_have_text("8,803.35")
        menu(maker,"Audit Log")
        expect(maker.locator("body")).to_contain_text("ปรับวงเงิน OD")
        print("Limits, alerts, approvals, pending, clearing, rejection and exact limit OK")
        browser.close()


if __name__ == "__main__":
    run()
