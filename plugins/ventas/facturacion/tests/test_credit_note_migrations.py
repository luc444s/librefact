from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_credit_note_migration_is_in_canonical_chain_after_0013():
    migration = ROOT / "migrations" / "0014_create_credit_notes.py"
    assert migration.is_file()
    assert 'revision = "0014"' in migration.read_text()
    assert not (ROOT / "facturacion" / "migrations").exists()


def test_migration_persists_source_environment_and_fiscal_sequence():
    source = (ROOT / "migrations" / "0014_create_credit_notes.py").read_text()
    assert "fiscal_emissions ADD COLUMN IF NOT EXISTS environment" in source
    assert "tenant_id, issuer_ruc, environment, document_type, series" in source
