"""Browser run for a fresh Amount review copy with the two internal lab users."""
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
                    d.accept("Amount review " + role + " review")
                else:
                    print(d.message[:400])
                    d.dismiss()
            p.on("dialog", dialog)
            p.goto("http://127.0.0.1:8095/odoo/express-desktop", timeout=90000)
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
        def page():
            menu(maker, "กระทบยอดธนาคาร")
            return maker.locator(".treasury")

        def entry():
            return page().locator("tr").filter(has=maker.get_by_text("P20", exact=True))

        def send(row, value, label, reject=False):
            row.get_by_text(label, exact=True).click()
            panel = maker.locator(".amount-review")
            amount = panel.locator("[name=splitValue]")
            submit = panel.get_by_text("ส่งตรวจยอด")
            for invalid in ("0", "-1", "1000", "0.001"):
                amount.fill(invalid)
                expect(submit).to_be_disabled()
            amount.fill(value)
            expect(panel).to_contain_text("700.00" if value == "300" else "199.75")
            submit.click()
            decide("ปฏิเสธ" if reject else "อนุมัติ")

        if not os.getenv("RESUME_OPEN"):
            for reject in (True,False):
                original = entry()
                expect(original).to_contain_text("1,000.00")
                send(original,"300","ย้อนตามจำนวนเงิน",reject)
        expect(entry()).to_contain_text("700.00")
        for status in ("รอตรวจ","รอ Statement"):
            child = page().locator("tr").filter(has_text="P20#").filter(has_text=status).filter(has_text="300.00")
            send(child,"100.25","แบ่งยอด")
        area = page()
        boxes = area.locator("tr").filter(has_text="P20#").locator("input[type=checkbox]")
        expect(boxes).to_have_count(4)
        for box in boxes.all():
            box.check()
        area.get_by_text("ส่งจับคู่กลุ่ม").click()
        decide()
        expect(entry()).to_contain_text("700.00")
        menu(maker,"Audit Log")
        expect(maker.locator("body")).to_contain_text("ย้อนตามจำนวนเงิน")
        expect(maker.locator("body")).to_contain_text("REV BNK1")
        menu(maker,"กระแสเงินสด")
        expect(maker.locator(".treasury .facts")).to_contain_text("19,439.85")
        print("Rejection, reversal 300/1000, split both sides 100.25/300, rematch and audit OK")
        browser.close()


if __name__ == "__main__":
    run()
