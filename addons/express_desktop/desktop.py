from math import isfinite

from odoo import api, models, fields, Command, _
from odoo.exceptions import UserError
from odoo.exceptions import AccessError


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    express_source_line_id = fields.Many2one(
        "account.move.line", copy=False, readonly=True, ondelete="restrict")


class AccountMove(models.Model):
    _inherit = "account.move"

    express_void_id = fields.Many2one("stock.picking", copy=False, readonly=True,
                                      check_company=True, ondelete="restrict")
    express_void_adjustment = fields.Monetary(copy=False, readonly=True)
    express_credit_count = fields.Integer(copy=False, readonly=True)
    express_return_id = fields.Many2one("stock.picking", copy=False, readonly=True,
                                        check_company=True, ondelete="restrict")
    express_return_reason = fields.Char(copy=False, readonly=True)
    express_cancel_reason = fields.Char(copy=False, readonly=True)
    express_return_adjustment = fields.Monetary(copy=False, readonly=True)
    express_stock_picking_id = fields.Many2one(
        "stock.picking", copy=False, readonly=True, check_company=True, ondelete="restrict")
    express_desktop_entry = fields.Boolean(copy=False, readonly=True)


class Desktop(models.AbstractModel):
    _inherit = "express.bridge"

    @api.model
    def desktop_data(self):
        if not self.env.su and not self.env.user.has_group("base.group_system"):
            raise AccessError("Administrator access required")
        company = self.env.company
        domain = [("company_id", "=", company.id)]
        links = self.env["ir.model.data"].search([("module", "=", "express_test")])

        def records(model, prefix):
            ids = links.filtered(lambda x: x.model == model and x.name.startswith(prefix)).mapped("res_id")
            return self.env[model].search(domain + [("id", "in", ids)])

        data = {"company": company.name, "currency": company.currency_id.name}
        for key, prefix in [("customers", "armas_"), ("vendors", "apmas_")]:
            data[key] = [dict(id=p.id, code=p.ref, name=p.name, phone=p.phone or "-",
                              address=" ".join(filter(None, [p.street, p.street2, p.zip])))
                         for p in records("res.partner", prefix)]
        products = records("product.template", "stmas_")
        data["products"] = [dict(id=p.id, code=p.default_code, name=p.name,
                                 qty=p.qty_available, cost=p.standard_price) for p in products]
        data["editable"] = (self.env.cr.dbname in ("express_bridge_lab", "express_bridge_lab_p8", "express_bridge_lab_p9", "express_bridge_lab_p10", "express_bridge_lab_p11")
                            and company.currency_id.name == "THB"
                            and self.env.user.has_group("account.group_account_invoice"))
        data["transfer"] = data["editable"] and self.env.user.has_group("stock.group_stock_user")
        data["warehouses"] = []
        data["cancelled"] = []
        data["today"] = fields.Date.context_today(self)
        for key, kind in [("sales", "out_invoice"), ("bills", "in_invoice")]:
            docs = records("account.move", kind + "_").filtered(
                lambda m: m.state == "draft" and m.move_type == kind and m.currency_id == company.currency_id)
            docs |= self.env["account.move"].search(domain + [
                ("express_desktop_entry", "=", True), ("move_type", "=", kind),
                ("state", "in", ["draft", "cancel"]), ("currency_id", "=", company.currency_id.id)])
            invoices = [dict(id=m.id, cancelled=m.state == "cancel", returned=m.express_return_id.name,
                              return_reason=m.express_return_reason, cancel_reason=m.express_cancel_reason,
                              adjustment=m.express_return_adjustment, picking=m.express_stock_picking_id.name,
                              warehouse=m.express_stock_picking_id.picking_type_id.warehouse_id.code,
                              partner=m.partner_id.id, due=m.invoice_date_due,
                              version=m.write_date.isoformat(), local=m.express_desktop_entry, code=m.ref, name=m.partner_id.name, date=m.invoice_date,
                              base=m.amount_untaxed, tax=m.amount_tax, amount=m.amount_total,
                              lines=[dict(line_id=l.id, product=l.product_id.product_tmpl_id.id, price=l.price_unit,
                                          discount=l.discount, name=l.product_id.display_name, qty=l.quantity,
                                          amount=l.price_subtotal) for l in m.invoice_line_ids
                                     if l.display_type == "product"])
                         for m in docs.sorted("invoice_date", reverse=True)]
            data[key] = [d for d in invoices if not d["cancelled"]]
            data["cancelled"].extend(d for d in invoices if d["cancelled"])
        data["credits"] = []
        sources = {r["id"]: r for r in data["sales"] + data["bills"]}
        credits = self.env["account.move"].search(domain + [
            ("move_type", "in", ["out_refund", "in_refund"]), ("state", "in", ["draft", "cancel"]),
            ("express_return_id", "!=", False), ("reversed_entry_id.express_desktop_entry", "=", True)])
        for c in credits:
            source = sources.get(c.reversed_entry_id.id)
            cancelled = c.state == "cancel"
            if not cancelled and source:
                source.setdefault("credits", []).append(c.ref)
                for line in c.invoice_line_ids:
                    for item in source["lines"]:
                        if item["line_id"] == line.express_source_line_id.id:
                            item["credited"] = round(item.get("credited", 0) + line.quantity, 2)
            data["cancelled" if cancelled else "credits"].append(dict(
                id=c.id, code=c.ref, name=c.partner_id.name, cancelled=cancelled,
                version=c.write_date.isoformat(), void_ref=c.express_void_id.name,
                cancel_reason=c.express_cancel_reason, void_adjustment=c.express_void_adjustment,
                warehouse=c.express_return_id.picking_type_id.warehouse_id.code,
                customer_credit=c.move_type == "out_refund",
                source_id=c.reversed_entry_id.id, source=c.reversed_entry_id.ref, date=c.invoice_date, base=c.amount_untaxed,
                tax=c.amount_tax, amount=c.amount_total, returned=c.express_return_id.name,
                return_reason=c.express_return_reason, adjustment=c.express_return_adjustment,
                lines=[dict(name=l.product_id.display_name, qty=l.quantity, amount=l.price_subtotal)
                       for l in c.invoice_line_ids]))
        data["stock"] = []
        for wh in self.env["stock.warehouse"].search(domain + [("code", "in", ["EX01", "EX02"])], order="code"):
            data["warehouses"].append(wh.code)
            items = products.filtered("is_storable")
            # Template totals can be cached across locations. Group actual internal quants.
            grouped = self.env["stock.quant"]._read_group(domain + [
                ("location_id", "child_of", wh.lot_stock_id.id),
                ("location_id.usage", "=", "internal"),
                ("product_id", "in", items.product_variant_ids.ids),
            ], ["product_id"], ["quantity:sum"])
            quantities = {variant.id: qty for variant, qty in grouped}
            for p in items:
                data["stock"].append(dict(id=f"{wh.id}-{p.id}", code=p.default_code,
                    name=p.name, loc=wh.code, qty=sum(quantities.get(v.id, 0) for v in p.product_variant_ids), cost=p.standard_price))
        return data

    @api.model
    def desktop_save(self, form):
        """Only accept fields from the lab editor. Never pass client ORM commands through."""
        env = self.env
        kind = form.get("kind")
        if kind not in ("sales", "bills") or not env.user.has_group("base.group_system"):
            raise AccessError("Desktop access required")
        env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [env.company.id])
        data = self.desktop_data()
        if not data["editable"]:
            raise AccessError("THB lab and billing access required")
        sale = kind == "sales"
        use = "sale" if sale else "purchase"
        move_type = "out_invoice" if sale else "in_invoice"
        tax = env["account.tax"].search([
            ("company_id", "=", env.company.id), ("type_tax_use", "=", use),
            ("name", "=", "Express Lab 7% " + use), ("amount_type", "=", "percent"),
            ("amount", "=", 7)])
        if len(tax) != 1 or tax.price_include:
            raise UserError(_("Check the exclusive 7% lab tax."))
        party = form.get("partner")
        if party not in [p["id"] for p in data["customers" if sale else "vendors"]]:
            raise UserError(_("Select a valid customer or vendor."))
        try:
            day = fields.Date.to_date(form["date"])
            due = fields.Date.to_date(form.get("due") or form["date"])
        except (ValueError, TypeError, KeyError):
            raise UserError(_("Invalid date."))
        if not day or not due or due < day:
            raise UserError(_("Due date cannot precede invoice date."))
        code = (form.get("code") or "").strip()
        if not code or len(code) > 50 or not 1 <= len(form.get("lines", [])) <= 100:
            raise UserError(_("Enter a reference and 1 to 100 product lines."))
        model = env["account.move"]
        move = model.browse()
        if form.get("id"):
            old = next((d for d in data[kind] if d["id"] == form["id"]), None)
            if not old or old["version"] != form.get("version") or old["code"] != code:
                raise UserError(_("Draft changed. Refresh before editing."))
            move = model.browse(old["id"])
            env.cr.execute("SELECT id FROM account_move WHERE id=%s FOR UPDATE", [move.id])
            if (move.express_stock_picking_id or move.state != "draft" or move.posted_before or move.invoice_payment_term_id
                    or any(l.display_type != "product" or l.tax_ids != tax
                           or l.product_uom_id != l.product_id.uom_id for l in move.invoice_line_ids)):
                raise UserError(_("Unsupported document. Review in Odoo."))
        if model.search_count([("company_id", "=", env.company.id), ("move_type", "=", move_type),
                               ("ref", "=ilike", code.replace("%", r"\%").replace("_", r"\_")),
                               ("id", "!=", move.id or 0)]):
            raise UserError(_("Reference already exists."))
        products = {p["id"] for p in data["products"]}
        commands = [Command.delete(line.id) for line in move.invoice_line_ids]
        for seq, line in enumerate(form["lines"], 1):
            pid = line.get("product")
            qty, price, discount = (line.get(k) for k in ("qty", "price", "discount"))
            if (pid not in products or not all(type(v) in (int, float) and isfinite(v)
                                               for v in (qty, price, discount))
                    or not 0 < qty <= 1e7 or not 0 <= price <= 1e9 or not 0 <= discount <= 100):
                raise UserError(_("Check product, quantity, price and discount."))
            variant = env["product.template"].browse(pid).product_variant_ids
            if len(variant) != 1:
                raise UserError(_("Select a single-variant product."))
            commands.append(Command.create(dict(sequence=seq, product_id=variant.id,
                quantity=qty, price_unit=price, discount=discount, tax_ids=[Command.set(tax.ids)])))
        vals = dict(partner_id=party, invoice_date=day, invoice_date_due=due,
                    invoice_payment_term_id=False, invoice_line_ids=commands)
        if move:
            move.write(vals)
        else:
            move = model.create(dict(vals, ref=code, move_type=move_type,
                                      express_desktop_entry=True, currency_id=env.company.currency_id.id))
        if (move.state != "draft" or move.company_id != env.company or move.move_type != move_type
                or move.invoice_date_due != due or len(move.invoice_line_ids) != len(form["lines"])
                or any(l.tax_ids != tax for l in move.invoice_line_ids)):
            raise UserError(_("Check draft values before saving."))
        return move.id

    @api.model
    def desktop_transfer(self, doc_id, version, kind, warehouse):
        """Complete a single full picking, without posting the invoice."""
        env = self.env
        if (not env.user.has_group("base.group_system")
                or not env.user.has_group("stock.group_stock_user")
                or not env.user.has_group("account.group_account_invoice")
                or env.cr.dbname not in ("express_bridge_lab", "express_bridge_lab_p8", "express_bridge_lab_p9", "express_bridge_lab_p10", "express_bridge_lab_p11")
                or env.company.currency_id.name != "THB"):
            raise AccessError("Inventory and billing access in the THB lab required")
        if warehouse not in ("EX01", "EX02") or kind not in ("sales", "bills"):
            raise UserError(_("Invalid warehouse or direction."))
        env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [env.company.id])
        doc = env["account.move"].search([
            ("id", "=", doc_id), ("company_id", "=", env.company.id),
            ("express_desktop_entry", "=", True), ("state", "=", "draft"),
            ("currency_id", "=", env.company.currency_id.id),
            ("move_type", "=", "out_invoice" if kind == "sales" else "in_invoice"),
        ])
        if not doc:
            raise UserError(_("Only new Desktop drafts can move stock."))
        doc.check_access("write")
        env.cr.execute("SELECT id FROM account_move WHERE id=%s FOR UPDATE", [doc.id])
        if doc.express_stock_picking_id or doc.posted_before or doc.write_date.isoformat() != version:
            raise UserError(_("Already transferred or changed. Refresh the draft."))
        wh = env["stock.warehouse"].search([
            ("company_id", "=", env.company.id), ("code", "=", warehouse)])
        if len(wh) != 1:
            raise UserError(_("Warehouse unavailable."))
        sale = kind == "sales"
        partner = doc.partner_id.with_company(env.company)
        operation = wh.out_type_id if sale else wh.in_type_id
        source = wh.lot_stock_id if sale else partner.property_stock_supplier
        target = partner.property_stock_customer if sale else wh.lot_stock_id
        if (not doc.invoice_line_ids or not operation.active or env.company.stock_move_email_validation
                or (sale and (target.usage != "customer" or wh.delivery_steps != "ship_only"))
                or (not sale and (source.usage != "supplier" or wh.reception_steps != "one_step"))):
            raise UserError(_("A one-step lab warehouse and product lines are required."))
        demand = {}
        commands = []
        for line in doc.invoice_line_ids:
            p = line.product_id.with_company(env.company)
            if (line.display_type != "product" or not p.is_storable or p.tracking != "none"
                    or p.company_id != env.company or p.valuation != "manual_periodic"
                    or p.cost_method != "average" or line.product_uom_id != p.uom_id
                    or line.quantity <= 0 or (not sale and line.price_subtotal <= 0)):
                raise UserError(_("Use untracked manual AVCO stock products with positive quantities and receipt costs."))
            demand[p] = demand.get(p, 0) + line.quantity
            commands.append(Command.create(dict(
                name=p.display_name, product_id=p.id, product_uom=p.uom_id.id,
                product_uom_qty=line.quantity, location_id=source.id, location_dest_id=target.id,
                price_unit=0 if sale else line.price_subtotal / line.quantity)))
        if sale:
            for product, qty in demand.items():
                available = env["stock.quant"]._get_available_quantity(product, source)
                if available < qty:
                    raise UserError(f"{warehouse} · {product.default_code} สินค้าไม่พอ (พร้อมจ่าย {available:g})")
        with env.cr.savepoint():
            picking = env["stock.picking"].with_context(tracking_disable=True).create(dict(
                picking_type_id=operation.id, partner_id=partner.id, origin=doc.ref,
                location_id=source.id, location_dest_id=target.id, move_ids=commands))
            picking.action_confirm()
            picking.action_assign()
            if sale and picking.state != "assigned":
                raise UserError(_("Insufficient available stock."))
            for move in picking.move_ids:
                if not sale:
                    move.quantity = move.product_uom_qty
                move.picked = True
            picking.with_context(skip_backorder=True, skip_sms=True).button_validate()
            done = {}
            for move in picking.move_ids:
                done[move.product_id] = done.get(move.product_id, 0) + move.quantity
            if (picking.state != "done" or done != demand or doc.state != "draft"
                    or picking.move_ids.stock_valuation_layer_ids.account_move_id):
                raise UserError(_("Transfer verification failed."))
            doc.express_stock_picking_id = picking
        return picking.name
