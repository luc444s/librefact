from pathlib import Path
def test_migration_is_canonical_and_non_destructive():
    root=Path(__file__).parents[2]; migration=root/"migrations"/"0018_create_debit_notes.py"
    assert migration.exists() and not (Path(__file__).parents[1]/"migrations").exists()
    text=migration.read_text(); assert "fiscal_debit_notes" in text and "Cannot remove issued" in text
