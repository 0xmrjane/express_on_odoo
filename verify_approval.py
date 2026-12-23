"""Browser run for a fresh Phase 19 copy with the three internal lab users."""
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
            p.goto("http://127.0.0.1:8090/odoo/express-desktop", timeout=90000)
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
        for i, key in enumerate(["m6", "m6", "m15"]):
            menu(maker, "ลงบัญชี")
            maker.locator(f'tr[data-key="{key}"] button').click()
            maker.get_by_role("button", name="ส่งคำขอ").click()
            decide("ปฏิเสธ" if i == 0 else "อนุมัติ")
        menu(maker, "50 ทวิ")
        maker.get_by_text("ขอออกแทน", exact=True).click()
        decide()
        menu(maker, "50 ทวิ")
        expect(maker.locator(".statement table")).to_contain_text("WHT-000003")
        menu(maker, "ปิดงวดบัญชี")
        maker.get_by_text("ขอเปิดงวด 2026-01").click()
        decide()
        menu(maker, "ลงบัญชี")
        expect(maker.locator('tr[data-key="m3"]')).to_contain_text("ขอ Post")
        menu(maker, "ปิดงวดบัญชี")
        maker.locator(".statement input[type=month]").fill("2026-01")
        maker.get_by_text("แสดงรายงาน", exact=True).click()
        maker.get_by_text("ขอปิดงวด", exact=True).click()
        decide()
        reader = login("reader")
        menu(reader, "Audit Log")
        expect(reader.locator("tbody tr")).to_have_count(12)
        menu(reader, "รออนุมัติ")
        expect(reader.locator("tbody tr")).to_have_count(0)
        print("Audit and queue OK")


if __name__ == "__main__":
    run()


def check_review(env):
    from odoo.exceptions import AccessError, UserError
    from odoo import Command
    from contextlib import contextmanager

    assert env.cr.dbname == "express_bridge_lab_p19"

    def role(name):
        user = env["res.users"].search([("login", "=", "lab19_" + name)])
        return env["express.bridge"].with_user(user)

    maker, checker, reader = map(role, ("maker", "checker", "reader"))
    data = reader.desktop_data()
    assert not data["queue"] and len(data["audit"]) == 12
    assert str(data["lockDate"]) == "2026-01-31"
    assert data["statements"]["register"]["rows"][-1][-1] == 810
    moves = env["account.move"].search([("state", "=", "posted")])
    assert len(moves) == 13
    assert all(m.currency_id.is_zero(sum(m.line_ids.mapped("balance"))) for m in moves)
    for field in ("debit", "credit"):
        assert round(sum(moves.line_ids.mapped(field)), 2) == 118737.44

    @contextmanager
    def denied():
        try:
            with env.cr.savepoint():
                yield
        except (AccessError, UserError):
            return
        raise AssertionError("Request should have been denied")

    version = next(r["version"] for r in data["ledger"] if r["key"] == "m7")
    for service in (maker, checker, reader):
        with denied():
            service.desktop_post("m7", version)
        with denied():
            service.desktop_close("2026-02", 5)
        with denied():
            service.env["express.review.event"].search([])
    with denied():
        reader.desktop_request("post", "m7", {"version": version}, "Test")
    with denied():
        checker.desktop_decide(data["audit"][0]["request"], True, "Replay")

    class Rollback(Exception):
        pass

    try:
        with env.cr.savepoint():
            rid = maker.desktop_request("cancel", "WHT-000002", {}, "Check cancellation")
            with denied():
                maker.desktop_request("cancel", "WHT-000002", {}, "Duplicate")
            maker.env.user.sudo().write({"groups_id": [Command.link(
                env.ref("express_payment_draft.group_checker").id)]})
            assert "checker" in maker._roles()
            with denied():
                maker.desktop_decide(rid, True, "Self approval")
            checker.desktop_decide(rid, True, "Confirmed")
            sheet = reader.desktop_statement("register", "2026-12")
            assert sheet["pending"] == 1 and sheet["rows"][-1][-1] == 720
            old = env["express.tax.certificate"].search([("serial", "=", "WHT-000002")])
            req = maker.desktop_request("issue", str(old.archived_line_id.id), {"details": dict(
                form="53", base="3000", rate="3", income="Lab", paid="2026-12-23")}, "Corrected")
            checker.desktop_decide(req, True, "Reissue")
            assert reader.desktop_statement("register", "2026-12")["rows"][-1][-1] == 810
            raise Rollback()
    except Rollback:
        pass
    assert len(reader.desktop_data()["audit"]) == 12
    print("Ledger, direct calls, replay, self approval, cancellation and reissue OK")
