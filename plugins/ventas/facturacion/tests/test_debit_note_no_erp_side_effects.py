from pathlib import Path
def test_debit_note_domain_does_not_import_erp_modules():
    source="\n".join(p.read_text() for p in (Path(__file__).parents[1]/"backend"/"debit_notes").glob("*.py"))
    for forbidden in ("plugins.stock","plugins.crm","plugins.productos","accounts_receivable","cash_"): assert forbidden not in source
