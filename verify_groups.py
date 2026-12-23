"""Browser run for a fresh Phase 22 copy with the two internal lab users."""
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
                    d.accept("Phase 22 " + role + " review")
                else:
                    print(d.message[:400])
                    d.dismiss()
            p.on("dialog", dialog)
            p.goto("http://127.0.0.1:8093/odoo/express-desktop", timeout=90000)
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

        def undo(key, bank, reject=False):
            page = area()
            row(page, key, bank).get_by_text("ย้อนกระทบยอด").click()
            decide("ปฏิเสธ" if reject else "อนุมัติ")
            print("undo", key, "rejected" if reject else "approved")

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
            for bank, entries in [("BNK1",[("OUT",-300)]),("BNK2",[("X",40),("Y",60),("B",200)])]:
                page = area()
                page.locator("select").first.select_option(bank)
                data = "date,reference,amount\n" + "".join(f"2026-12-23,{ref}{k},{n}\n" for k,n in entries)
                page.locator("input[type=file]").set_input_files(dict(name="group.csv", mimeType="text/csv", buffer=data.encode()))
                page.get_by_text("ส่งตรวจ Statement").click()
                decide()

        for keys, bank in [(["OUT","A","B"],"BNK1"),(["X","Y","A"],"BNK2")]:
            group(keys, bank)
            undo(keys[0], bank, reject=True)
            undo(keys[0], bank)
            group(keys, bank)
        undo("B","BNK2")
        page = area()
        rows = row(page,"B","BNK2")
        expect(rows).to_have_count(2)
        for box in rows.locator("input[type=checkbox]").all():
            box.check()
        page.get_by_text("ส่งจับคู่กลุ่ม").click()
        decide()
        page = area()
        expect(page.locator("tr").filter(has_text=ref).get_by_text("ย้อนกระทบยอด")).to_have_count(4)
        menu(maker,"Audit Log")
        expect(maker.locator("body")).to_contain_text("REV ")
        menu(maker,"กระแสเงินสด")
        expect(maker.locator(".treasury .facts")).to_contain_text("19,439.85")
        print("Both directions, reject, reverse, rematch, audit and cash OK")
        browser.close()


if __name__ == "__main__":
    run()
