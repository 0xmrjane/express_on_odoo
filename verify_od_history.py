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
            p.goto("http://127.0.0.1:8099/odoo/express-desktop", timeout=90000)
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
        def cash():
            menu(maker,"เงินสดและธนาคาร")
            return maker.locator(".od-panel")

        def policy(value, reject):
            box = cash()
            entry = box.locator("[name=alertPercent]")
            button = box.get_by_text("ส่งปรับเกณฑ์เตือน")
            for bad in ["0","101","80","50.5"]:
                entry.fill(bad)
                expect(button).to_be_disabled()
            entry.fill(value)
            expect(button).to_be_enabled()
            button.click()
            expect(maker.locator("header h2")).to_have_text("รออนุมัติ")
            expect(maker.locator("body")).to_contain_text("80% → " + value + "%")
            decide("ปฏิเสธ" if reject else "อนุมัติ")

        if not os.getenv("CHECK_ONLY"):
            policy("75", True)
            policy("75", False)
        box=cash()
        expect(box.locator("[data-bank=BNK1]")).to_contain_text("75%")
        expect(box.locator("[data-bank=BNK2]")).to_contain_text("80%")
        box.locator("summary").click()
        last=box.locator('[data-day="2026-12-23"]')
        prior=box.locator('[data-day="2026-12-22"]')
        expect(last).to_contain_text("75%")
        expect(last).to_contain_text("-1,005.35")
        expect(prior).to_contain_text("80%")
        expect(prior).to_contain_text("เกินวงเงิน OD 1,380.35")
        box.locator("[name=historyBank]").select_option("BNK2")
        expect(last).to_contain_text("8,803.35")
        box.locator("[name=historyMonth]").fill("2026-11")
        expect(box.locator("[data-day]")).to_have_count(30)
        menu(maker,"Audit Log")
        expect(maker.locator("body")).to_contain_text("เกณฑ์เตือน OD")
        print("Alert approval, rejection, history, month, accounts and audit OK")
        browser.close()


if __name__ == "__main__":
    run()


def controls(env):
    """Run from a fresh lab shell after the browser test."""
    from odoo.exceptions import AccessError, UserError

    if env.cr.dbname != "express_bridge_lab_p28":
        raise ValueError("Wrong lab")
    try:
        maker, checker, reader = [env["express.bridge"].with_user(
            env["res.users"].search([("login", "=", "lab19_" + role)]))
            for role in ("maker", "checker", "reader")]

        def reject(fn, *args):
            try:
                fn(*args)
            except (AccessError, UserError):
                return
            raise AssertionError("Unexpected acceptance")

        def request(code, value):
            return ("od_alert", "Alert:" + code, {"bank":code,"percent":value}, "threshold test")

        def snapshot():
            return {r["code"]:r for r in reader.desktop_data()["overdraft"]}

        for value in (0,101,True,50.5,"90",80):
            reject(maker.desktop_request, *request("BNK2", value))
        reject(maker.desktop_request, *request("CSH1", 75))
        reject(reader.desktop_request, *request("BNK2", 75))
        req = maker.desktop_request(*request("BNK2", 90))
        reject(maker.desktop_request, *request("BNK2", 65))
        reject(maker.desktop_decide, req, True, "self")
        before = snapshot()
        assert before["BNK2"]["threshold"] == 80 and before["BNK2"]["nextThreshold"] == 90
        checker.desktop_decide(req, True, "approved")
        after = snapshot()
        assert after["BNK2"]["threshold"] == 90 and after["BNK1"]["threshold"] == 75
        for code, row in after.items():
            assert row["limit"] == before[code]["limit"]
            assert row["available"] == before[code]["available"]
            assert sum(x.get("net",0) for x in row["history"]) == row["balance"]
        args = dict(day="2026-12-23",bank="BNK1",other="BNK2",amount="0.01")
        assert maker.desktop_request("transfer","OD-HISTORY-CHECK",args,"over limit")["blocked"]
        print("Roles, validation, duplicates, pending, effective threshold, ledger and OD cap OK")
    finally:
        env.cr.rollback()
