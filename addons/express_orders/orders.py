"""Native orders for the isolated Desktop company, with independent confirmation."""
from datetime import datetime, time, timedelta
from math import isfinite

from odoo import api, fields, models, Command
from odoo.exceptions import AccessError, UserError

LAB = "express_bridge_lab_p33"
KINDS = {"quotes": "ใบเสนอราคา", "saleOrders": "ใบสั่งขาย", "purchaseOrders": "ใบสั่งซื้อ"}


class SaleOrder(models.Model):
    _inherit = "sale.order"

    express_kind = fields.Selection([("quotes", "Quotation"), ("saleOrders", "Order")],
                                    readonly=True, copy=False)


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    express_kind = fields.Selection([("purchaseOrders", "Purchase")], readonly=True, copy=False)


def number(value, maximum, minimum=0):
    if type(value) not in (int, float) or not minimum <= value <= maximum or not isfinite(value) or round(value, 2) != value:
        raise UserError("ตรวจจำนวน ราคา และส่วนลด (ไม่เกินสองตำแหน่ง)")
    return value


class Orders(models.AbstractModel):
    _inherit = "express.bridge"

    def _orders(self, kind):
        if self.env.cr.dbname != LAB or kind not in KINDS:
            raise AccessError("Invalid order workspace")
        return self.env["purchase.order" if kind == "purchaseOrders" else "sale.order"]

    def _order_row(self, doc):
        buy = doc._name == "purchase.order"
        wh = doc.picking_type_id.warehouse_id if buy else doc.warehouse_id
        due = (doc.date_planned + timedelta(hours=7)).date() if buy and doc.date_planned else (
            doc.validity_date if not buy else False)
        lines = [dict(product=l.product_id.product_tmpl_id.id, name=l.product_id.display_name,
                      qty=l.product_qty if buy else l.product_uom_qty, price=l.price_unit,
                      discount=l.discount, subtotal=l.price_subtotal)
                 for l in doc.order_line if not l.display_type]
        return dict(id=doc.id, code=doc.name, kind=doc.express_kind, state=doc.state,
                    partner=doc.partner_id.id, name=doc.partner_id.name, wh=wh.code,
                    date=(doc.date_order + timedelta(hours=7)).date(), due=due or "",
                    base=doc.amount_untaxed, tax=doc.amount_tax, amount=doc.amount_total,
                    lines=lines, version="|".join(f"{r.id}:{r.write_date.isoformat()}"
                                                  for r in [doc, *doc.order_line]),
                    pickings=", ".join(doc.picking_ids.mapped("name")))

    @api.model
    def desktop_data(self):
        data = super().desktop_data()
        if self.env.cr.dbname != LAB:
            return data
        svc = self._service()
        for kind in KINDS:
            docs = svc._orders(kind).search([("company_id", "=", svc.env.company.id),
                                              ("express_kind", "=", kind)], order="id desc")
            data[kind] = [svc._order_row(doc) for doc in docs]
            pending = svc._pending_orders(kind)
            for row in data[kind]:
                row["pending"] = f"{kind}:{row['id']}" in pending
        return data

    def _pending_orders(self, kind):
        return self.env["express.approval"].search([
            ("company_id", "=", self.env.company.id), ("state", "=", "pending"),
            ("action", "=", "order_confirm"), ("target", "=like", kind + ":%")]).mapped("target")

    def _order_draft(self, values):
        kind = values["kind"]
        doc = self._orders(kind).search([("company_id", "=", self.env.company.id),
            ("express_kind", "=", kind), ("id", "=", values["id"]), ("state", "=", "draft")])
        if not doc or doc.currency_id != self.env.company.currency_id or self._order_row(doc)["version"] != values.get("version"):
            raise UserError("เอกสารเปลี่ยนแล้ว โปรดโหลดใหม่")
        return doc

    def _master(self, model, prefix, rid):
        if type(rid) is not int:
            raise UserError("เลือกคู่ค้าและสินค้า")
        rec = self.env[model].search([("company_id", "=", self.env.company.id), ("id", "=", rid)])
        if not rec or not self.env["ir.model.data"].search_count([
                ("module", "=", "express_test"), ("model", "=", model), ("res_id", "=", rid),
                ("name", "=like", prefix + "%")]):
            raise UserError("ไม่พบข้อมูลทะเบียน Express")
        return rec

    @api.model
    def desktop_order(self, values, cancel=False):
        if self.env.cr.dbname != LAB or "maker" not in self._roles():
            raise AccessError("Maker required")
        svc = self._service()
        svc._od_lock()
        kind = values["kind"]
        model = svc._orders(kind)
        buy = kind == "purchaseOrders"
        doc = svc._order_draft(values) if values.get("id") else model
        if doc and f"{kind}:{doc.id}" in svc._pending_orders(kind):
            raise UserError("รออนุมัติอยู่")
        if cancel:
            if not doc:
                raise UserError("เลือกฉบับร่าง")
            if buy:
                doc.button_cancel()
            else:
                doc._action_cancel()
            return doc.id
        partner = svc._master("res.partner", "apmas_" if buy else "armas_", values.get("partner"))
        env = svc.env
        wh = env["stock.warehouse"].search([("company_id", "=", env.company.id),
            ("code", "in", ["EX01", "EX02"]), ("code", "=", values.get("wh"))])
        if not wh or not 1 <= len(values.get("lines", [])) <= 100:
            raise UserError("เลือกคลังและระบุสินค้า 1–100 บรรทัด")
        use = "purchase" if buy else "sale"
        tax = env["account.tax"].search([("company_id", "=", env.company.id),
            ("type_tax_use", "=", use), ("amount", "=", 7), ("amount_type", "=", "percent")])
        if len(tax) != 1 or tax.price_include:
            raise UserError("ตรวจสอบภาษี 7% แยกนอก")
        vals = dict(partner_id=partner.id)
        if kind != "saleOrders":
            due = fields.Date.to_date(values.get("due"))
            if not due or due < (fields.Datetime.now() + timedelta(hours=7)).date():
                raise UserError("ระบุวันที่ตั้งแต่วันนี้")
            if not buy:
                vals["validity_date"] = due
        if buy:
            vals["picking_type_id"] = wh.in_type_id.id
        else:
            vals["warehouse_id"] = wh.id
            if doc:
                vals["pricelist_id"] = doc.pricelist_id.id
            else:
                prices = env["product.pricelist"]
                thb = prices.search([("company_id", "=", env.company.id),
                                     ("currency_id", "=", env.company.currency_id.id)], limit=1)
                if not thb:
                    thb = prices.create(dict(name="Express THB", company_id=env.company.id,
                                             currency_id=env.company.currency_id.id))
                vals["pricelist_id"] = thb.id
        commands = [Command.clear()] if doc else []
        for line in values["lines"]:
            template = svc._master("product.template", "stmas_", line["product"])
            product = template.product_variant_ids
            if len(product) != 1 or not (product.purchase_ok if buy else product.sale_ok):
                raise UserError("ไม่สามารถใช้สินค้านี้ได้")
            qty = number(line.get("qty"), 1000000, 0.01)
            entry = dict(product_id=product.id, name=product.display_name, product_uom=product.uom_id.id,
                         price_unit=number(line.get("price"), 100000000),
                         discount=number(line.get("discount"), 100))
            if buy:
                entry.update(product_qty=qty, taxes_id=[Command.set(tax.ids)],
                             date_planned=datetime.combine(due, time(5)))
            else:
                entry.update(product_uom_qty=qty, tax_id=[Command.set(tax.ids)])
            commands.append(Command.create(entry))
        vals["order_line"] = commands
        if doc:
            doc.write(vals)
        else:
            doc = model.create(dict(vals, express_kind=kind))
        if buy:
            # Changing the vendor schedules Odoo's supplier price computation.
            # Apply the entered terms after it has finished.
            doc.order_line.flush_recordset()
            for item, raw in zip(doc.order_line, values["lines"], strict=True):
                item.write(dict(price_unit=raw["price"], discount=raw["discount"],
                                date_planned=datetime.combine(due, time(5))))
        if doc.currency_id != env.company.currency_id:
            raise UserError("รองรับเฉพาะเงินบาท")
        return doc.id

    def _describe(self, action, target, values):
        if action != "order_confirm":
            return super()._describe(action, target, values)
        kind = values["kind"]
        doc = self._order_draft(values)
        row = self._order_row(doc)
        if target != f"{kind}:{doc.id}" or not row["lines"]:
            raise UserError("ตรวจสอบเอกสาร")
        if kind == "quotes" and (not row["due"] or row["due"] < (fields.Datetime.now() + timedelta(hours=7)).date()):
            raise UserError("ใบเสนอราคาหมดอายุ")
        detail = " / ".join(f"{l['name']} × {l['qty']:g} @ {l['price']:,.2f} ลด {l['discount']:g}%"
                            for l in row["lines"])
        return (f"{KINDS[kind]} {doc.name} · {row['name']} · {row['wh']} · "
                f"{len(row['lines'])} รายการ · {doc.amount_total:,.2f} THB · {detail}")

    def _execute_request(self, req):
        if req.action != "order_confirm":
            return super()._execute_request(req)
        doc = self._order_draft(req.payload)
        if doc._name == "purchase.order":
            doc.button_confirm()
            if doc.state not in ("purchase", "done"):
                raise UserError("ต้องตรวจสอบเงื่อนไขอนุมัติของ Odoo")
        else:
            doc.action_confirm()
            doc.express_kind = "saleOrders"
        return doc.name
