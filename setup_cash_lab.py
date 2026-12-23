def setup_cash_lab(env):
    if env.cr.dbname != "express_bridge_lab_p20":
        raise ValueError("Phase 20 only")
    model = env["account.journal"].with_context(tracking_disable=True)
    for code, kind, title in [("BNK2", "bank", "Lab Bank B"), ("PETTY", "cash", "Petty cash")]:
        if not model.search_count([("company_id", "=", env.company.id), ("code", "=", code)]):
            model.create(dict(company_id=env.company.id, code=code, type=kind, name=title))
