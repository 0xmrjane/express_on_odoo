from collections import defaultdict
from pathlib import Path

from odoo import models
from odoo.exceptions import UserError
from odoo.addons.express_bridge.reader import rows


def check(ok, message):
    if not ok:
        raise UserError(message)


class OpeningStock(models.AbstractModel):
    _inherit = "express.bridge"

    def _opening_stock(self):
        env = self.env
        config = env["ir.config_parameter"].sudo()
        folder = Path(config.get_param("express_bridge.folder") or "")
        check(env.cr.dbname == "express_bridge_lab" and folder.is_absolute()
              and config.get_param("express_bridge.database") == env.cr.dbname
              and config.get_param("express_bridge.company") == str(env.company.id)
              and env.company.currency_id.name == "THB", "THB lab only")
        env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [env.company.id])
        with env.cr.savepoint():
            return self._load_opening(folder)

    def _load_opening(self, folder):
        env = self.env
        money = env.company.currency_id.round
        balances = {}
        totals = defaultdict(lambda: [0, 0])
        for row in rows(folder / "STLOC.DBF"):
            sku, loc = row["STKCOD"], row["LOCCOD"].decode()
            qty, value = row["LOCBAL"], money(row["LOCVAL"])
            check(loc in ("01", "02") and (sku, loc) not in balances
                  and (qty or not value) and qty * value >= 0, "Review STLOC")
            balances[sku, loc] = (qty, value, row["UNITPR"])
            totals[sku][0] += qty
            totals[sku][1] += value
        check(len(balances) == 50 and len(totals) == 25, "Expected lab snapshot")
        products = {}
        for row in rows(folder / "STMAS.DBF"):
            sku = row["STKCOD"]
            qty, value = totals.get(sku, (0, 0))
            check(qty == row["TOTBAL"] and money(value) == money(row["TOTVAL"]),
                  "STMAS and STLOC disagree")
            if sku in totals:
                product = env.ref("express_test.stmas_" + sku.hex()).product_variant_ids
                check(len(product) == 1 and product.company_id == env.company
                      and product.default_code == sku.decode("cp874"), "Review product")
                products[sku] = product
        check(products.keys() == totals.keys(), "Missing product")
        warehouses = env["stock.warehouse"]
        locations = {}
        for loc in ("01", "02"):
            wh = warehouses.search([("company_id", "=", env.company.id), ("code", "=", "EX"+loc)])
            if not wh:
                wh = warehouses.create(dict(name="Express Lab " + loc, code="EX"+loc))
            locations[loc] = wh.lot_stock_id
        moves = env["stock.move"]
        layers = env["stock.valuation.layer"]
        quants = env["stock.quant"]
        marker = "express_bridge.opening_loaded"
        config = env["ir.config_parameter"].sudo()
        if not config.get_param(marker):
            check(not moves.search_count([]) and not layers.search_count([])
                  and not quants.search_count([]), "Opening requires empty lab inventory")
            category = env["product.category"].create(dict(name="Express Lab AVCO",
                property_cost_method="average", property_valuation="manual_periodic"))
            for sku, product in products.items():
                product.product_tmpl_id.write(dict(categ_id=category.id, is_storable=True))
                check(product.valuation == "manual_periodic" and product.cost_method == "average",
                      "Manual valuation required")
                qty, value = totals[sku]
                if qty < 0:
                    # The sample has zero UNITPR on shortages. Use signed value / quantity.
                    product.standard_price = value / qty
            for (sku, loc), (qty, value, _) in balances.items():
                if not qty:
                    continue
                p = products[sku]
                src, dst = p.property_stock_inventory, locations[loc]
                if qty < 0:
                    src, dst = dst, src
                move = moves.create(dict(name="Express opening " + loc, origin="Express STLOC",
                    product_id=p.id, product_uom=p.uom_id.id, product_uom_qty=abs(qty),
                    location_id=src.id, location_dest_id=dst.id, is_inventory=True,
                    price_unit=value / qty))
                move.quantity = abs(qty)
                move.picked = True
                move._action_done()
            config.set_param(marker, "1")
        # Re-read native Odoo quantities and valuation layers, including zero rows.
        env.invalidate_all()
        report = []
        for (sku, loc), (qty, value, unit) in balances.items():
            product, location = products[sku], locations[loc]
            domain = [("product_id", "=", product.id)]
            actual = sum(quants.search(domain + [("location_id", "=", location.id)]).mapped("quantity"))
            svl = layers.search(domain + ["|", ("stock_move_id.location_id", "=", location.id),
                                         ("stock_move_id.location_dest_id", "=", location.id)])
            cost = money(sum(svl.mapped("value")))
            check(actual == qty == sum(svl.mapped("quantity")) and cost == value
                  and not svl.account_move_id, f"Mismatch {loc} {product.default_code}: {actual}, {cost}")
            if qty > 0:
                check(abs(cost / qty - unit) <= 0.00051, "Review Express unit cost")
            report.append([loc, product.default_code, qty, actual, value, cost, unit,
                           round(cost / actual, 6) if actual else "", product.standard_price])
        for sku, product in products.items():
            qty, value = totals[sku]
            if qty:
                check(abs(product.standard_price - value / qty) < 0.0051,
                      "Average cost mismatch " + product.default_code)
            check(product.qty_available == qty and money(product.value_svl) == money(value),
                  "Product mismatch " + product.default_code)
        return sorted(report)
