import logging
from pathlib import Path

from odoo import api, fields, models
from odoo.exceptions import UserError
from .reader import rows

_logger = logging.getLogger(__name__)


class Product(models.Model):
    _inherit = "product.template"

    express_unit_code = fields.Char(copy=False, readonly=True)


class Bridge(models.AbstractModel):
    _name = "express.bridge"
    _description = "Express master data import"

    @api.model
    def _sync(self):
        config = self.env["ir.config_parameter"].sudo()
        folder = config.get_param("express_bridge.folder")
        if not folder or not Path(folder).is_absolute() or config.get_param(
            "express_bridge.database"
        ) != self.env.cr.dbname or str(self.env.company.id) != config.get_param("express_bridge.company"):
            raise UserError("Check the Express folder, database and company settings.")
        self.env.cr.execute("SELECT pg_try_advisory_xact_lock(180043, %s)", [self.env.company.id])
        if not self.env.cr.fetchone()[0]:
            raise UserError("Express import already running.")
        with self.env.cr.savepoint():
            return self._import_folder(Path(folder))

    def _import_folder(self, folder):
        result = {}
        for table, key, label in [
            ("ARMAS", "CUSCOD", "CUSNAM"),
            ("APMAS", "SUPCOD", "SUPNAM"),
            ("STMAS", "STKCOD", "STKDES"),
        ]:
            product = table == "STMAS"
            model = self.env["product.template" if product else "res.partner"].with_context(
                lang=None, tracking_disable=True, active_test=False
            )
            stats = result[table] = dict(created=0, updated=0, unchanged=0)
            seen = set()
            for row in rows(folder / (table + ".DBF")):
                def value(field):
                    return row[field].decode("cp874").replace("\xa0", " ").strip() or False

                code = row[key].decode("cp874")
                name = value(label)
                if not code.strip() or not name or code in seen:
                    raise UserError("Missing name or invalid/duplicate code in " + table)
                seen.add(code)
                uid = table.lower() + "_" + row[key].hex()
                record = self.env.ref("express_test." + uid, raise_if_not_found=False)
                vals = {"name": name}
                if product:
                    vals.update(default_code=code, express_unit_code=value("QUCOD"))
                else:
                    vals.update(ref=code, phone=value("TELNUM"), street=value("ADDR01"),
                                street2=value("ADDR02"), zip=value("ZIPCOD"))
                if record:
                    if record._name != model._name or record.company_id != self.env.company:
                        raise UserError("Unexpected model or company for " + uid)
                    record = model.browse(record.id)
                    if product and len(record.product_variant_ids) != 1:
                        raise UserError("Review variants before syncing " + uid)
                    changes = {k: v for k, v in vals.items() if record[k] != v}
                    if changes:
                        record.write(changes)
                    stats["updated" if changes else "unchanged"] += 1
                    continue
                # Set ranks only on creation. Odoo can increase them later.
                if not product:
                    vals["customer_rank" if table == "ARMAS" else "supplier_rank"] = 1
                record = model.create(dict(vals, company_id=self.env.company.id))
                self.env["ir.model.data"].sudo().create({
                    "module": "express_test", "name": uid, "model": model._name,
                    "res_id": record.id, "noupdate": True,
                })
                stats["created"] += 1
        _logger.info("Express master sync %s", result)
        return result
