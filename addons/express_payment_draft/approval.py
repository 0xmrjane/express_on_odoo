from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError


LAB = ("express_bridge_lab_p19", "express_bridge_lab_p20", "express_bridge_lab_p21", "express_bridge_lab_p22", "express_bridge_lab_p23", "express_bridge_lab_p24", "express_bridge_lab_p25", "express_bridge_lab_p26", "express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33")


class Approval(models.Model):
    _name = "express.approval"
    _description = "Desktop review request"
    _order = "id desc"

    company_id = fields.Many2one("res.company", required=True)
    maker_id = fields.Many2one("res.users", required=True)
    action = fields.Char(required=True)
    target = fields.Char(required=True)
    summary = fields.Char(required=True)
    reason = fields.Char(required=True)
    payload = fields.Json(required=True)
    state = fields.Selection([("pending", "Pending"), ("approved", "Approved"),
                              ("rejected", "Rejected")], default="pending", required=True)


class Event(models.Model):
    _name = "express.review.event"
    _description = "Desktop review audit trail"
    _order = "id desc"

    request_id = fields.Many2one("express.approval", ondelete="restrict", required=True)
    actor_id = fields.Many2one("res.users", required=True)
    event = fields.Char(required=True)
    note = fields.Char(required=True)


class Workflow(models.AbstractModel):
    _inherit = "express.bridge"

    def _roles(self):
        user = self.env.user
        if self.env.cr.dbname not in LAB or not user.has_group("base.group_user"):
            raise AccessError("Phase 19 internal access required")
        roles = [r for r in ("maker", "checker", "reader")
                 if user.has_group("express_payment_draft.group_" + r)]
        if not roles:
            raise AccessError("Assign an Express Desktop role")
        return roles

    def _service(self):
        self._roles()
        company = self.env.company
        if company not in self.env.user.company_ids or company.currency_id.name != "THB":
            raise AccessError("Invalid company")
        return self.with_context({}, allowed_company_ids=company.ids, tracking_disable=True,
                                 mail_notify_force_send=False).sudo()

    @api.model
    def desktop_statement(self, *args, **kwargs):
        if self.env.cr.dbname in LAB and not self.env.su:
            return super(Workflow, self._service()).desktop_statement(*args, **kwargs)
        return super().desktop_statement(*args, **kwargs)

    @api.model
    def desktop_data(self):
        if self.env.cr.dbname not in LAB:
            return super().desktop_data()
        service = self._service()
        data = super(Workflow, service).desktop_data()
        env = service.env
        domain = [("company_id", "=", env.company.id)]
        pending = env["express.approval"].search(domain + [("state", "=", "pending")])
        data["roles"] = self._roles()
        data["lockDate"] = env.company.fiscalyear_lock_date
        data["queue"] = [dict(id=r.id, action=r.action, summary=r.summary, reason=r.reason,
                              items=r.payload.get("rows", []) if r.action == "statement" else [], maker=r.maker_id.name, own=r.maker_id.id == self.env.uid,
                              time=r.create_date) for r in pending]
        events = env["express.review.event"].search([("request_id.company_id", "=", env.company.id)])
        data["audit"] = [dict(id=e.id, request=e.request_id.id, action=e.request_id.action,
                              summary=e.request_id.summary, actor=e.actor_id.name, time=e.create_date,
                              event=e.event, note=e.note) for e in events]
        for row in data["ledger"]:
            row["pending"] = row["key"] in pending.mapped("target")
        return data

    def _controlled(self):
        if self.env.cr.dbname in LAB and not self.env.su:
            raise AccessError("Submit a request for independent approval")

    @api.model
    def desktop_post(self, key, version):
        self._controlled()
        return super().desktop_post(key, version)

    @api.model
    def desktop_withhold(self, key, version, amount):
        self._controlled()
        return super().desktop_withhold(key, version, amount)

    @api.model
    def desktop_calculated_wht(self, key, version, base, rate):
        self._controlled()
        return super().desktop_calculated_wht(key, version, base, rate)

    @api.model
    def desktop_issue(self, choice, details):
        self._controlled()
        return super().desktop_issue(choice, details)

    @api.model
    def desktop_close(self, month, draft_count):
        self._controlled()
        return super().desktop_close(month, draft_count)

    def _event(self, req, event, note):
        self.env["express.review.event"].create(dict(request_id=req.id, actor_id=self.env.uid,
                                                     event=event, note=note))

    def _describe(self, action, target, values):
        company = self.env.company
        if action in ("post", "withhold"):
            docs, payments = self._posting_records()
            pay = target.startswith("p")
            record = (payments if pay else docs).filtered(
                lambda r: target == ("p" if pay else "m") + str(r.id))
            if not record or record.write_date.isoformat() != values.get("version"):
                raise UserError("Refresh the document")
            number = record.payment_reference if pay else record.ref
            if action == "post":
                if record.state != "draft":
                    raise UserError("Draft required")
                self._check_open(record.date if pay else min(record.date, record.invoice_date))
                amount = record.amount if pay else record.amount_total
            else:
                if pay or record.state != "posted":
                    raise UserError("Posted bill required")
                amount = self._calculate(values.get("base"), values.get("rate"))
            return f"{number} · {record.partner_id.name} · {record.date} · {amount:,.2f} THB"
        if action in ("cancel", "replace"):
            cert = self._certificates().filtered(lambda c: c.serial == target)
            if not cert:
                raise UserError("Certificate no longer active")
            self._check_open(cert.paid)
            return f"{target} · {cert.snapshot['name']} · {cert.snapshot['tax']:,.2f} THB"
        if action == "issue":
            details = values["details"]
            sheet = self.desktop_statement("cert", choice=target, details=details)
            if sheet.get("registered") or sheet.get("choice") != target:
                raise UserError("Select an unregistered line")
            tax = self._calculate(details.get("base"), details.get("rate"))
            return f"{sheet['rows'][0][1]} · PND {details.get('form')} · {tax:,.2f} THB"
        if action in ("close", "reopen"):
            first, last = self._month(target)
            lock = company.fiscalyear_lock_date
            if action == "reopen":
                if not lock or last != lock:
                    raise UserError("Only the most recently locked month can be reopened")
                return f"{lock} → {first - timedelta(days=1)}"
            self._check_open(last)
            return f"{lock} → {last} · {values['drafts']} Draft"
        raise UserError("Unknown action")

    @api.model
    def desktop_request(self, action, target, values, reason):
        if "maker" not in self._roles():
            raise AccessError("Requester role required")
        service = self._service()
        service._guard_tax()
        if not isinstance(reason, str) or not reason.strip() or not isinstance(target, str) or not target:
            raise UserError("Specify target and reason")
        controlled = self.env.cr.dbname in ("express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33") and action in ("pay", "transfer", "od_limit")
        if controlled or (self.env.cr.dbname in ("express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33") and action in ("od_alert", "od_time", "order_confirm")):
            service._od_lock()
        summary = service._describe(action, target, values)
        model = service.env["express.approval"]
        if model.search_count([("company_id", "=", service.env.company.id),
                               ("target", "=", target), ("state", "=", "pending")]):
            raise UserError("Already pending")
        blocked = service._od_check(action, values) if controlled else ""
        req = model.create(dict(state="rejected" if blocked else "pending", company_id=service.env.company.id, maker_id=self.env.uid,
                                action=action, target=target, payload=values or {"target": target},
                                reason=reason.strip()[:250], summary=summary))
        if blocked:
            service._event(req, "blocked", req.reason + " · " + blocked)
            return {"blocked": blocked}
        service._event(req, "pending", req.reason)
        return req.id

    @api.model
    def desktop_decide(self, request_id, approve, note):
        if "checker" not in self._roles() or type(approve) is not bool:
            raise AccessError("Approver role required")
        service = self._service()
        service._guard_tax()
        req = service.env["express.approval"].search([
            ("company_id", "=", service.env.company.id), ("id", "=", request_id), ("state", "=", "pending")])
        if not req or req.maker_id.id == self.env.uid or not note.strip():
            raise AccessError("Independent review and a reason are required")
        od_lab = self.env.cr.dbname in ("express_bridge_lab_p27", "express_bridge_lab_p28", "express_bridge_lab_p29", "express_bridge_lab_p30", "express_bridge_lab_p31", "express_bridge_lab_p33")
        if od_lab:
            service._od_lock()
        result = ""
        if approve:
            if service._describe(req.action, req.target, req.payload) != req.summary:
                raise UserError("Request changed. Reject and resubmit.")
            if od_lab and req.action in ("pay", "transfer", "od_limit"):
                blocked = service._od_check(req.action, req.payload, req.id)
                if blocked:
                    req.state = "rejected"
                    service._event(req, "blocked", note.strip()[:250] + " · " + blocked)
                    return {"blocked": blocked}
            result = service._execute_request(req)
        req.state = "approved" if approve else "rejected"
        service._event(req, req.state, note.strip()[:250] + (" · " + str(result) if result else ""))
        return True

    def _execute_request(self, req):
        op, key, vals = req.action, req.target, req.payload
        if op == "post":
            return self.desktop_post(key, vals["version"])
        if op == "withhold":
            return self.desktop_calculated_wht(key, vals["version"], vals["base"], vals["rate"])
        if op == "issue":
            return self.desktop_issue(key, vals["details"])
        if op == "close":
            return self.desktop_close(key, vals["drafts"])
        if op == "reopen":
            first, _ = self._month(key)
            self.env.company.write({"fiscalyear_lock_date": first - timedelta(days=1)})
            return str(first)
        cert = self._certificates().filtered(lambda c: c.serial == key)
        line = cert.line_id
        cert.write({"archived_line_id": line.id, "line_id": False})
        cert.flush_recordset(["line_id", "archived_line_id"])
        if op == "cancel":
            return key
        serial = self.env.ref("express_payment_draft.wht_seq").next_by_id()
        snap = dict(cert.snapshot)
        snap["rows"] = [[label, serial if value == key else value] for label, value in snap["rows"]]
        snap["rows"].insert(0, ["แทนฉบับเดิม", key])
        self.env["express.tax.certificate"].create(dict(
            company_id=cert.company_id.id, line_id=line.id, serial=serial,
            form=cert.form, paid=cert.paid, snapshot=snap))
        return serial
