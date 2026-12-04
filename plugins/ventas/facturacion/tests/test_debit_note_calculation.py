from decimal import Decimal
import pytest
from plugins.ventas.facturacion.backend.debit_notes.calculation import distribute,money,split_gross
def test_taxable_igv_and_total_use_decimal():
    assert split_gross("11.80","18")== (Decimal("10.00"),Decimal("1.80"),Decimal("11.80"))
def test_residue_is_assigned_deterministically_to_last_line():
    rows=distribute("0.05",[{"total":"1","tax_rate":"18"},{"total":"1","tax_rate":"18"}])
    assert [x["total"] for x in rows]==[Decimal("0.03"),Decimal("0.02")]
    assert sum(x["total"] for x in rows)==Decimal("0.05")
def test_non_positive_nan_and_infinite_are_rejected():
    for value in ("0","-1","NaN","Infinity"):
        with pytest.raises(ValueError): money(value)
