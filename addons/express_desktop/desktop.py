from odoo import api, models
from odoo.exceptions import AccessError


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
        for key, kind in [("sales", "out_invoice"), ("bills", "in_invoice")]:
            docs = records("account.move", kind + "_").filtered(
                lambda m: m.state == "draft" and m.move_type == kind and m.currency_id == company.currency_id)
            data[key] = [dict(id=m.id, code=m.ref, name=m.partner_id.name, date=m.invoice_date,
                              base=m.amount_untaxed, tax=m.amount_tax, amount=m.amount_total,
                              lines=[dict(name=l.product_id.display_name, qty=l.quantity,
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
