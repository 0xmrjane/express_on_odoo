from collections import defaultdict
from datetime import datetime
from pathlib import Path

from odoo import Command, models
from odoo.exceptions import UserError
from .reader import rows


def date(raw):
    return datetime.strptime(raw.decode(), "%Y%m%d").date()


class InvoiceBridge(models.AbstractModel):
    _inherit = "express.bridge"

    def _sync_drafts(self):
        env = self.env
        config = env["ir.config_parameter"].sudo()
        folder = Path(config.get_param("express_bridge.folder") or "")
        if (env.cr.dbname != "express_bridge_lab" or not folder.is_absolute()
                or config.get_param("express_bridge.database") != env.cr.dbname
                or config.get_param("express_bridge.company") != str(env.company.id)
                or env.company.currency_id.name != "THB"):
            raise UserError("Check the THB lab and snapshot settings.")
        env.cr.execute("SELECT pg_advisory_xact_lock(180043, %s)", [env.company.id])
        details = defaultdict(list)
        for line in rows(folder / "STCRD.DBF"):
            # Kit components carry allocated values already included in the parent.
            if not line["PSTKCOD"]:
                details[line["DOCNUM"]].append(line)
        report = []
        with env.cr.savepoint():
            for table, party, master, kind, prefixes, use in [
                ("ARTRN", "CUSCOD", "armas", "out_invoice", {b"1": b"HS", b"3": b"IV"}, "sale"),
                ("APTRN", "SUPCOD", "apmas", "in_invoice", {b"1": b"HP", b"3": b"RR"}, "purchase"),
            ]:
                tax = env["account.tax"].search([
                    ("company_id", "=", env.company.id), ("type_tax_use", "=", use),
                    ("name", "=", "Express Lab 7% " + use), ("amount", "=", 7),
                    ("amount_type", "=", "percent"),
                ])
                if len(tax) != 1 or tax.price_include:
                    raise UserError("Missing exclusive lab tax: " + use)
                seen = set()
                for header in rows(folder / (table + ".DBF")):
                    number = header["DOCNUM"]
                    if header["RECTYP"] not in prefixes or number.startswith((b"IVBF/", b"RRBF/")):
                        continue
                    if (number in seen or number[:2] != prefixes[header["RECTYP"]]
                            or not number[2:].isdigit() or header["DOCSTAT"] != b"N"
                            or header["FLGVAT"] != b"2" or header["VATRAT"] != b"7.00"
                            or header["DISCAMT"] or header["ADVAMT"] or not details[number]):
                        raise UserError("Review header: " + number.decode("cp874"))
                    seen.add(number)
                    partner = env.ref("express_test." + master + "_" + header[party].hex())
                    report.append(self._draft(header, details[number], party, partner, kind, tax))
        return report

    def _draft(self, h, items, party, partner, kind, tax):
        env = self.env
        ref = h["DOCNUM"].decode()
        currency = env.company.currency_id
        lines = []
        expected = {}
        for item in items:
            seq = int(item["SEQNUM"])
            qty, price = item["TRNQTY"], item["UNITPR"]
            gross = qty * price
            discount = item["DISCAMT"]
            product = env.ref("express_test.stmas_" + item["STKCOD"].hex()).product_variant_ids
            if (seq in expected or qty <= 0 or not 0 <= discount <= gross
                    or item["TFACTOR"] != 1 or item["PEOPLE"] != h[party]
                    or item["DOCDAT"] != h["DOCDAT"] or len(product) != 1
                    or product.company_id != env.company or partner.company_id != env.company
                    or currency.compare_amounts(gross - discount, item["TRNVAL"])):
                raise UserError("Review line: " + ref)
            pct = 100 * discount / gross if gross else 0
            lines.append(Command.create(dict(sequence=seq, product_id=product.id,
                quantity=qty, price_unit=price, discount=pct, tax_ids=[Command.set(tax.ids)])))
            expected[seq] = (product.id, qty, price, pct, currency.round(item["TRNVAL"]))
        uid = "express_test." + kind + "_" + ref
        move = env.ref(uid, raise_if_not_found=False)
        created = not move
        day = date(h["DOCDAT"])
        due = date(h["DUEDAT"]) if h["DUEDAT"] else day
        if created:
            move = env["account.move"].create(dict(move_type=kind, partner_id=partner.id,
                ref=ref, invoice_date=day, invoice_date_due=due, invoice_payment_term_id=False,
                currency_id=currency.id, invoice_line_ids=lines))
            env["ir.model.data"].sudo().create(dict(module="express_test", name=uid.split(".")[1],
                model="account.move", res_id=move.id, noupdate=True))
        # Never overwrite a reviewed draft or a posted document.
        if (move.state != "draft" or move.partner_id != partner or move.ref != ref
                or move.move_type != kind or move.company_id != env.company
                or move.currency_id != currency or move.invoice_date != day
                or move.invoice_date_due != due or len(move.invoice_line_ids) != len(expected)):
            raise UserError("Review draft: " + ref)
        for line in move.invoice_line_ids:
            actual = (line.product_id.id, line.quantity, line.price_unit, line.discount,
                      currency.round(line.price_subtotal))
            if actual != expected.pop(line.sequence, None) or line.tax_ids != tax:
                raise UserError("Line mismatch: " + ref)
        source = [currency.round(h[k]) for k in ("TOTAL", "VATAMT", "NETAMT")]
        actual = [currency.round(v) for v in (move.amount_untaxed, move.amount_tax, move.amount_total)]
        if actual != source:
            raise UserError(f"{ref}: {source} != {actual}")
        return [ref, kind, move.id, move.state, created, len(items), *source, *actual]
