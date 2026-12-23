"""Per-journal alerts and posted daily balances, using Bangkok approval dates."""
from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from .overdraft import limit_cents


LAB = "express_bridge_lab_p28"


def percent(value):
    if type(value) is not int or not 1 <= value <= 100:
        raise UserError("กรอกเกณฑ์เตือนเป็นจำนวนเต็ม 1–100%")
    return value


class ODHistory(models.AbstractModel):
    _inherit = "express.bridge"

    def _od_events(self):
        return self.env["express.review.event"].search([
            ("request_id.company_id", "=", self.env.company.id),
            ("request_id.action", "in", ("od_limit", "od_alert")),
            ("request_id.state", "=", "approved"), ("event", "=", "approved"),
        ], order="create_date, id")

    def _describe(self, action, target, values):
        if action != "od_alert" or self.env.cr.dbname != LAB:
            return super()._describe(action, target, values)
        code = self._od_journal(values.get("bank")).code
        new = percent(values.get("percent"))
        old = 80
        for event in self._od_events():
            req = event.request_id
            if req.action == action and req.payload["bank"] == code:
                old = req.payload["percent"]
        if target != "Alert:" + code or old == new:
            raise UserError("ตรวจบัญชีและระบุเกณฑ์ใหม่")
        return f"{code} · เตือนเมื่อใช้ OD {old}% → {new}%"

    def _execute_request(self, req):
        if req.action == "od_alert" and self.env.cr.dbname == LAB:
            # The approved event is the policy record and its effective time.
            return req.summary
        return super()._execute_request(req)

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if self.env.cr.dbname != LAB:
            return data
        svc = self._service()
        events = svc._od_events()
        pending = svc.env["express.approval"].search([
            ("company_id", "=", svc.env.company.id), ("action", "=", "od_alert"),
            ("state", "=", "pending")])
        data["odToday"] = (fields.Datetime.now() + timedelta(hours=7)).date().isoformat()
        for bank in data["overdraft"]:
            code = bank["code"]
            days = defaultdict(dict)
            bank["threshold"] = 80
            bank["nextThreshold"] = next((r.payload["percent"] for r in pending
                                           if r.payload["bank"] == code), None)
            for event in events:
                req = event.request_id
                if req.payload["bank"] != code:
                    continue
                day = (event.create_date + timedelta(hours=7)).date()
                if req.action == "od_limit":
                    days[day]["limit"] = limit_cents(req.payload["limit"])
                else:
                    days[day]["threshold"] = bank["threshold"] = percent(req.payload["percent"])
            account = svc._od_journal(code).default_account_id
            lines = svc.env["account.move.line"].search([
                ("company_id", "=", svc.env.company.id), ("account_id", "=", account.id),
                ("parent_state", "=", "posted")])
            for line in lines:
                item = days[line.date]
                item["net"] = item.get("net", 0) + round(line.balance * 100)
            bank["history"] = [dict(day=k.isoformat(), **days[k]) for k in sorted(days)]
        thresholds = {b["code"]: b["threshold"] for b in data["overdraft"]}
        for row in data["queue"]:
            if row.get("od"):
                req = svc.env["express.approval"].browse(row["id"])
                row["od"]["threshold"] = thresholds[req.payload["bank"]]
        return data
