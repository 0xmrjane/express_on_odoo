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

        if os.getenv("OD_CORRECTION_TEST"):
            def legacy():
                box = cash()
                box.locator("summary").first.click()
                box.locator("[name=historyBank]").select_option("BNK2")
                box.locator(".od-legacy summary").click()
                return box.locator('[data-move="230"]')

            for decision in ("ปฏิเสธ", "อนุมัติ"):
                item = legacy()
                expect(item).to_contain_text("BNK2/2026/00022")
                item.locator("input").fill("2026-12-24T07:17:01")
                item.locator("button").click()
                expect(maker.locator("article")).to_contain_text("07:17:01")
                decide(decision)
                expect(checker.locator("article")).to_contain_text("07:17:01")
            expect(legacy()).to_have_count(0)
            print("Legacy review, rejection, approval, audit and removal OK")
            browser.close()
            return

        from datetime import date
        today = date.today().isoformat()
        ref = os.getenv("BANK_TEST_REF", "HOLD29")

        posting = os.getenv("POSTING_TEST")
        def report(pending, clearing, available):
            box = cash()
            box.locator("summary").first.click()
            box.locator("[name=historyBank]").select_option("BNK2")
            row = box.locator(f'[data-day="{today}"]')
            expect(row.locator(".held-pending")).to_have_text(pending)
            expect(row.locator(".held-clearing")).to_have_text(clearing)
            expect(row.locator(".od-available")).to_have_text(available)
            expect(box.locator("[data-bank=BNK2] td").nth(5)).to_have_text(available)
            if posting:
                row.locator("button").click()
                detail = box.locator(".od-detail")
                expect(detail).to_contain_text("คงเหลือรออนุมัติ " + pending + " · รอกระทบยอด " + clearing)
                expect(detail).to_contain_text(ref)
                detail.locator("button").click()
            print("Report",pending,clearing,available)
            return box

        def submit(op, amount):
            cash()
            form = maker.locator(".treasury form")
            form.locator("[name=op]").select_option(op)
            form.locator("[name=bank]").select_option("BNK2")
            form.locator("[name=day]").fill(today)
            form.locator("[name=ref]").fill(ref+op)
            form.locator("[name=amount]").fill(amount)
            if op == "pay":
                form.locator("[name=bill]").select_option("m13")
            form.get_by_text("ส่งคำขอ").click()
            expect(maker.locator("header h2")).to_have_text("รออนุมัติ")

        step = int(os.getenv("RESUME_STEP", "0"))
        if step < 1:
            submit("transfer","600")
        if step < 2:
            report("600.00","0.00","7,603.35" if posting else "8,203.35")
            menu(maker,"รออนุมัติ")
            decide()
        if step < 3:
            report("0.00","600.00","7,603.35" if posting else "8,203.35")
            submit("pay","200")
        if step < 4:
            box = report("200.00","600.00","7,403.35" if posting else "8,003.35")
            box.locator("[name=documentView]").check()
            expect(box.locator(".od-available")).to_have_count(0)
            menu(maker,"รออนุมัติ")
            decide("ปฏิเสธ")
        if step < 5:
            report("0.00","600.00","7,603.35" if posting else "8,203.35")
        for i, (code, amount) in enumerate([("BNK2",-600),("BNK1",600)]):
            if step > 5+i:
                continue
            menu(maker,"กระทบยอดธนาคาร")
            area=maker.locator(".treasury")
            area.locator("select").first.select_option(code)
            csv=f"date,reference,amount\n{today},{ref}transfer,{amount}\n".encode()
            area.locator("input[type=file]").set_input_files(dict(name="holds.csv",mimeType="text/csv",buffer=csv))
            area.get_by_text("ส่งตรวจ Statement").click()
            decide()
        box = report("0.00","0.00","7,603.35" if posting else "8,203.35")
        expect(box.locator('[data-day="2026-12-23"] .od-available')).to_have_text("8,803.35")
        box.locator("[name=historyBank]").select_option("BNK1")
        expect(box.locator(f'[data-day="{today}"] .od-available')).to_have_text("1,200.00" if posting else "600.00")
        expect(box.locator('[data-day="2026-12-22"] .od-available')).to_have_text("0.00")
        box.locator("[name=documentView]").check()
        expect(box.locator('[data-day="2026-12-22"]')).to_contain_text("-1,380.35")
        print("Daily availability, both holds, rejection, settlement and document view OK")
        browser.close()


if __name__ == "__main__":
    run()


def controls(env):
    """Simulate Bangkok day boundaries in memory. No audit timestamps are edited."""
    from datetime import date, datetime
    from types import SimpleNamespace
    from unittest.mock import patch
    if env.cr.dbname != "express_bridge_lab_p29":
        raise ValueError("Wrong lab")
    try:
        maker, checker, reader = [env["express.bridge"].with_user(
            env["res.users"].search([("login", "=", "lab19_" + role)]))
            for role in ("maker", "checker", "reader")]
        svc = reader._service()
        assert svc._od_day(SimpleNamespace(create_date=datetime(2026,11,30,17))) == date(2026,12,1)
        args = dict(bank="BNK2", other="BNK1", day="2026-12-22", amount="125.25")
        req = maker.desktop_request("transfer","DAY-CHECK",args,"hold")
        checker.desktop_decide(req,True,"approve")
        rows = [dict(day=args["day"],ref="DAY-CHECK",amount=-125.25)]
        statement = maker.desktop_request("statement","BNK2/DAY-CHECK",dict(bank="BNK2",rows=rows),"match")
        checker.desktop_decide(statement,True,"match")
        pair = svc._cash_items().filtered(lambda i: i.reference == "DAY-CHECK" and i.journal_id.code == "BNK2")
        st = pair.statement_id
        original = type(svc)._od_day

        def simulated(self, record):
            if record._name == "express.review.event" and record.request_id.id == req:
                return date(2026,11,30) if record.event == "pending" else date(2026,12,2)
            if record._name == "account.move.line" and record.move_id == st.move_id:
                return date(2026,12,4)
            return original(self,record)

        with patch.object(type(svc), "_od_day", simulated):
            bank = next(r for r in reader.desktop_data()["overdraft"] if r["code"] == "BNK2")
            assert bank["historyVerified"]
            history = {r["day"]: r for r in bank["history"]}
            for day, waiting, clearing, net in [("2026-11-30",12525,0,0),
                    ("2026-12-02",0,12525,0), ("2026-12-04",0,0,-12525)]:
                entry = history[day]
                assert (entry["pending"],entry["clearing"],entry["recorded"]) == (waiting,clearing,net)
        undo = maker.desktop_request("unmatch", f"undo:{st.id}", {"ids": pair.ids}, "reverse")
        checker.desktop_decide(undo,True,"approved")
        bank = next(r for r in maker.desktop_data()["overdraft"] if r["code"] == "BNK2")
        assert bank["historyVerified"] and bank["clearing"] == 12525
        alert = maker.desktop_request("od_alert","Alert:BNK2",dict(bank="BNK2",percent=60),"check")
        checker.desktop_decide(alert,True,"approved")
        assert reader._service()._od_events()[-1].request_id.id == alert
        print("Month boundary, approval, backdated settlement, reversal and alert approval OK")
    finally:
        env.cr.rollback()
