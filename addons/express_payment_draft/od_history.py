"""Per-journal alerts and posted daily balances, using Bangkok approval dates."""
from collections import defaultdict
from datetime import datetime, timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from .overdraft import limit_cents, OUTGOING
from .treasury import cents


RESERVATIONS = "express_bridge_lab_p29"
POSTING = "express_bridge_lab_p30"
CORRECTIONS = ("express_bridge_lab_p31", "express_bridge_lab_p33")
LAB = ("express_bridge_lab_p28", RESERVATIONS, POSTING, *CORRECTIONS)


class AccountMove(models.Model):
    _inherit = "account.move"

    express_posted_at = fields.Datetime(readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals["express_posted_at"] = fields.Datetime.now() if vals.get("state") == "posted" else False
        return super().create(vals_list)

    def write(self, vals):
        if "express_posted_at" in vals:
            raise UserError("เวลาโพสต์กำหนดโดยระบบ")
        if vals.get("state") == "posted":
            entering = self.filtered(lambda move: move.state != "posted")
            if entering:
                super(AccountMove, entering).write(dict(vals, express_posted_at=fields.Datetime.now()))
                self = self - entering
                if not self:
                    return True
        return super().write(vals)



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
        if action == "od_time":
            return self._od_correction(target, values)[2]
        if action != "od_alert" or self.env.cr.dbname not in LAB:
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
        if req.action == "od_time":
            move, stamp, summary = self._od_correction(req.target, req.payload)
            super(AccountMove, move).write({"express_posted_at": stamp})
            return summary
        if req.action == "od_alert" and self.env.cr.dbname in LAB:
            # The approved event is the policy record and its effective time.
            return req.summary
        return super()._execute_request(req)

    def _od_day(self, record):
        return (record.create_date + timedelta(hours=7)).date()

    def _od_legs(self, journal, adjustments):
        clearing = self._adjustment_account("101404")
        related = adjustments.filtered(lambda a: journal in a.group_id.items.journal_id)
        moves = related.clearing_id.move_id | related.reversal_id
        return self.env["account.move.line"].search([
            ("company_id", "=", self.env.company.id), ("parent_state", "=", "posted"),
            ("account_id", "=", clearing.id), "|", ("move_id", "in", moves.ids),
            "&", ("journal_id", "=", journal.id), ("move_id.statement_line_id", "!=", False)])

    def _od_correction(self, target, values):
        if self.env.cr.dbname not in CORRECTIONS or not isinstance(values, dict):
            raise UserError("ไม่รองรับการแก้เวลา")
        journal = self._od_journal(values.get("bank"))
        mid = values.get("move")
        if type(mid) is not int or target != f"ODTime:{mid}":
            raise UserError("ตรวจสอบเลขที่ใบสำคัญ")
        move = self.env["account.move"].search([
            ("id", "=", mid), ("company_id", "=", self.env.company.id),
            ("state", "=", "posted"), ("express_posted_at", "=", False)])
        adjustments = self.env["express.bank.adjustment"].search([
            ("group_id.company_id", "=", self.env.company.id)])
        lines = move.line_ids.filtered(lambda l: l.account_id == journal.default_account_id)
        lines |= move.line_ids & self._od_legs(journal, adjustments)
        if not lines:
            raise UserError("รายการนี้ไม่มีเครื่องหมาย * แล้ว")
        try:
            local = datetime.fromisoformat(values.get("time"))
            if local.tzinfo or local.microsecond:
                raise ValueError
            stamp = local - timedelta(hours=7)
        except (ValueError, TypeError, OverflowError):
            raise UserError("ระบุวันเวลาไทยให้ถูกต้อง")
        if stamp < move.create_date.replace(microsecond=0) or stamp > fields.Datetime.now():
            raise UserError("เวลาต้องไม่ก่อนสร้างใบสำคัญและไม่เกินเวลาปัจจุบัน")
        previous = sorted({str((l.create_date + timedelta(hours=7)).replace(microsecond=0)) for l in lines})
        summary = (f"{journal.code} · {move.name} · วันที่เอกสาร {move.date} · "
                   f"เวลาไทยโดยประมาณ {', '.join(previous)} → {local}")
        return move, stamp, summary

    def _od_reservations(self, bank, days, lines, events, adjustments, today):
        """Replay outgoing requests and posted clearing legs, not current match flags."""
        code = bank["code"]
        journal = self._od_journal(code)
        deltas = defaultdict(lambda: [0, 0, 0])
        details = []
        exact = self.env.cr.dbname in (POSTING, *CORRECTIONS)

        def posting_day(line):
            if not exact:
                return self._od_day(line)
            stamp = line.move_id.express_posted_at
            day = ((stamp or line.create_date) + timedelta(hours=7)).date()
            if not stamp:
                days[day]["estimated"] = True
            return day

        def detail(stamp, label, approval, clearing):
            if exact and (approval or clearing):
                details.append(dict(time=(stamp + timedelta(hours=7)).isoformat(" ", "seconds"),
                                    label=label, pending=approval, clearing=clearing))

        pending = {}
        for event in events:
            req = event.request_id
            if req.payload["bank"] != code:
                continue
            day = self._od_day(event)
            n = cents(req.payload["amount"])
            label = f"#{req.id} {req.summary}"
            if event.event == "pending" and req.id not in pending:
                detail(event.create_date, label, n, 0)
                pending[req.id] = n
                deltas[day][1] += n
            elif event.event in ("approved", "rejected", "blocked"):
                # A request refused at submission has no pending event.
                released = pending.pop(req.id, 0)
                detail(event.create_date, label, -released, n if event.event == "approved" else 0)
                deltas[day][1] -= released
                if event.event == "approved":
                    deltas[day][2] += n

        # Statement debits against outstanding payments consume the hold.
        # Credits on a reversal open it again. Include both sides of replaced
        # fee documents, even when the group is no longer active.
        legs = self._od_legs(journal, adjustments)
        for leg in legs:
            amount = -round(leg.balance * 100)
            deltas[posting_day(leg)][2] += amount
            stamp = leg.move_id.express_posted_at
            detail(stamp or leg.create_date, leg.move_id.name + ("" if stamp else " (เวลาโดยประมาณ)"),
                   0, amount)
        bank["holdDetails"] = sorted(details, key=lambda row: row["time"])
        for line in lines:
            deltas[posting_day(line)][0] += round(line.balance * 100)

        balance = held = waiting = 0
        deltas.setdefault(today, [0, 0, 0])
        for day in sorted(deltas):
            net, submitted, matched = deltas[day]
            balance += net
            held += submitted
            waiting += matched
            days[day].update(recorded=net, pending=held, clearing=waiting)
        # External entries or incomplete old audit trails must not silently
        # turn into a plausible historical available amount.
        bank["historyVerified"] = (
            (balance, held, waiting) == (bank["balance"], bank["pending"], bank["clearing"])
            and all(d.get("pending", 0) >= 0 and d.get("clearing", 0) >= 0 for d in days.values()))
        days[today].update(pending=bank["pending"], clearing=bank["clearing"],
                           liveBalance=bank["balance"])

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if self.env.cr.dbname not in LAB:
            return data
        svc = self._service()
        events = svc._od_events()
        pending = svc.env["express.approval"].search([
            ("company_id", "=", svc.env.company.id), ("action", "=", "od_alert"),
            ("state", "=", "pending")])
        data["odToday"] = (fields.Datetime.now() + timedelta(hours=7)).date().isoformat()
        data["odReservations"] = self.env.cr.dbname in (RESERVATIONS, POSTING, *CORRECTIONS)
        data["odPosting"] = self.env.cr.dbname in (POSTING, *CORRECTIONS)
        data["odCorrections"] = self.env.cr.dbname in CORRECTIONS
        time_pending = set()
        if data["odCorrections"]:
            time_pending = set(svc.env["express.approval"].search([
                ("company_id", "=", svc.env.company.id), ("action", "=", "od_time"),
                ("state", "=", "pending")]).mapped("target"))
        if data["odReservations"]:
            outgoing = svc.env["express.review.event"].search([
                ("request_id.company_id", "=", svc.env.company.id),
                ("request_id.action", "in", OUTGOING)], order="create_date, id")
            adjustments = svc.env["express.bank.adjustment"].search([
                ("group_id.company_id", "=", svc.env.company.id)])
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
            if data["odReservations"]:
                svc._od_reservations(bank, days, lines, outgoing, adjustments,
                                     fields.Date.to_date(data["odToday"]))
            if data["odCorrections"]:
                sources = lines | svc._od_legs(svc._od_journal(code), adjustments)
                bank["legacy"] = [dict(
                    id=m.id, name=m.name, date=m.date, ref=m.ref or "",
                    created=(m.create_date + timedelta(hours=7)).isoformat(" ", "seconds"),
                    estimates=sorted({(l.create_date + timedelta(hours=7)).isoformat(" ", "seconds")
                                      for l in m.line_ids & sources}),
                    pending=f"ODTime:{m.id}" in time_pending)
                    for m in sources.move_id if not m.express_posted_at]
            bank["history"] = [dict(day=k.isoformat(), **days[k]) for k in sorted(days)]
        thresholds = {b["code"]: b["threshold"] for b in data["overdraft"]}
        for row in data["queue"]:
            if row.get("od"):
                req = svc.env["express.approval"].browse(row["id"])
                row["od"]["threshold"] = thresholds[req.payload["bank"]]
        return data
