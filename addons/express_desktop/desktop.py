from math import isfinite

from odoo import api, models, fields, Command, _
from odoo.exceptions import UserError
from odoo.exceptions import AccessError


class AccountMove(models.Model):
    _inherit = "account.move"

    express_desktop_entry = fields.Boolean(copy=False, readonly=True)


class Desktop(models.AbstractModel):
    _inherit = "express.bridge"

    @api.model
    def desktop_data(self):
        if not self.env.user.has_group("base.group_system"):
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
        data["editable"] = (self.env.cr.dbname == "express_bridge_lab"
                            and company.currency_id.name == "THB"
                            and self.env.user.has_group("account.group_account_invoice"))
        data["today"] = fields.Date.context_today(self)
        for key, kind in [("sales", "out_invoice"), ("bills", "in_invoice")]:
            docs = records("account.move", kind + "_").filtered(
                lambda m: m.state == "draft" and m.move_type == kind and m.currency_id == company.currency_id)
            docs |= self.env["account.move"].search(domain + [
                ("express_desktop_entry", "=", True), ("move_type", "=", kind),
                ("state", "=", "draft"), ("currency_id", "=", company.currency_id.id)])
            data[key] = [dict(id=m.id, partner=m.partner_id.id, due=m.invoice_date_due,
                              version=m.write_date.isoformat(), local=m.express_desktop_entry, code=m.ref, name=m.partner_id.name, date=m.invoice_date,
                              base=m.amount_untaxed, tax=m.amount_tax, amount=m.amount_total,
                              lines=[dict(product=l.product_id.product_tmpl_id.id, price=l.price_unit,
                                          discount=l.discount, name=l.product_id.display_name, qty=l.quantity,
                                          amount=l.price_subtotal) for l in m.invoice_line_ids
                                     if l.display_type == "product"])
                         for m in docs.sorted("invoice_date", reverse=True)]
        data["stock"] = []
        for wh in self.env["stock.warehouse"].search(domain + [("code", "in", ["EX01", "EX02"])], order="code"):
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
            if (move.state != "draft" or move.posted_before or move.invoice_payment_term_id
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
