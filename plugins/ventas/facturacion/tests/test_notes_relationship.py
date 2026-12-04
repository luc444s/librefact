from __future__ import annotations

from sqlalchemy import UniqueConstraint

from plugins.ventas.facturacion.backend.models import (
    FiscalCreditNote,
    FiscalCreditNoteItem,
    FiscalDebitNote,
    FiscalDebitNoteItem,
)


def _unique_column_sets(table) -> set[tuple[str, ...]]:
    return {
        tuple(sorted(constraint.columns.keys()))
        for constraint in table.constraints
        if isinstance(constraint, UniqueConstraint)
    }


def test_credit_notes_are_one_to_many_per_emission():
    """A single emission can accumulate multiple independent credit notes."""

    unique_sets = _unique_column_sets(FiscalCreditNote.__table__)

    assert ("affected_emission_id",) not in unique_sets
    assert all("affected_emission_id" not in columns for columns in unique_sets)
    affected_column = FiscalCreditNote.affected_emission_id.property.columns[0]
    assert not affected_column.unique and affected_column.index
    assert {
        ("environment", "idempotency_key", "tenant_id"),
        ("environment", "issuer_ruc", "number", "series", "tenant_id"),
    }.issubset(unique_sets)


def test_debit_notes_are_one_to_many_per_emission():
    """A single emission can accumulate multiple independent debit notes."""

    unique_sets = _unique_column_sets(FiscalDebitNote.__table__)

    assert ("affected_emission_id",) not in unique_sets
    assert all("affected_emission_id" not in columns for columns in unique_sets)
    affected_column = FiscalDebitNote.affected_emission_id.property.columns[0]
    assert not affected_column.unique and affected_column.index
    assert {
        ("environment", "idempotency_key", "tenant_id"),
        ("environment", "issuer_ruc", "number", "series", "tenant_id"),
    }.issubset(unique_sets)


def test_credit_and_debit_note_lines_can_repeat_original_items_across_notes():
    """Line uniqueness is scoped to each note, never to the original emission."""

    credit_unique_sets = _unique_column_sets(FiscalCreditNoteItem.__table__)
    assert ("credit_note_id", "emission_item_id") in credit_unique_sets
    assert ("emission_item_id",) not in credit_unique_sets
    assert _unique_column_sets(FiscalDebitNoteItem.__table__) == set()
