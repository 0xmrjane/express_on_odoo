from pathlib import Path
from tempfile import TemporaryDirectory
from shutil import copytree
from odoo.addons.express_bridge.reader import rows, schema

assert env.cr.dbname == "express_bridge_lab"
folder = Path("snapshot").resolve()
params = env["ir.config_parameter"].sudo()
for key, val in [("folder", folder), ("database", env.cr.dbname), ("company", env.company.id)]:
    params.set_param("express_bridge." + key, str(val))
cron = env.ref("express_bridge.sync_masters")
cron.method_direct_trigger()
bridge = env["express.bridge"]
stats = bridge._sync()
print(stats)
for table, count, key, label in [
    ("ARMAS", 8, "CUSCOD", "CUSNAM"), ("APMAS", 4, "SUPCOD", "SUPNAM"),
    ("STMAS", 31, "STKCOD", "STKDES"),
]:
    assert stats[table] == dict(created=0, updated=0, unchanged=count)
    ids = set()
    for row in rows(folder / (table + ".DBF")):
        rec = env.ref("express_test." + table.lower() + "_" + row[key].hex())
        assert rec.name == row[label].decode("cp874").replace("\xa0", " ").strip()
        if table == "STMAS":
            assert rec.default_code == row[key].decode("cp874") and len(rec.product_variant_ids) == 1
        else:
            assert rec.ref == row[key].decode("cp874")
            assert rec.customer_rank if table == "ARMAS" else rec.supplier_rank
        ids.add(rec.id)
    assert len(ids) == count
env.cr.commit()
with TemporaryDirectory() as tmp:
    test = copytree(folder, Path(tmp) / "copy")
    p = test / "ARMAS.DBF"
    _, h, _, fields = schema(p)
    _, _, offset, width, _ = next(f for f in fields if f[0] == "CUSNAM")
    with p.open("r+b") as f:
        f.seek(h + offset)
        f.write(b"Changed".ljust(width))
    params.set_param("express_bridge.folder", str(test))
    assert sum(s["updated"] for s in bridge._sync().values()) == 1
    env.cr.rollback()
    env.invalidate_all(flush=False)
    env.registry.clear_cache()
    assert params.get_param("express_bridge.folder") == str(folder)
    assert bridge._sync() == stats
    print("PASS: cron, repeat, single change and rollback")

