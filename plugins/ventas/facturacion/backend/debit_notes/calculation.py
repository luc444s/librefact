from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
CENT = Decimal("0.01")
def money(value) -> Decimal:
    try: result = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc: raise ValueError("Importe inválido") from exc
    if not result.is_finite() or result <= 0: raise ValueError("Importe debe ser positivo y finito")
    return result.quantize(CENT, rounding=ROUND_HALF_UP)
def split_gross(gross, rate):
    total=money(gross); tax_rate=Decimal(str(rate))
    taxable=(total/(Decimal("1")+tax_rate/Decimal("100"))).quantize(CENT, rounding=ROUND_HALF_UP)
    return taxable, total-taxable, total
def distribute(gross, lines):
    total=money(gross); weights=[Decimal(str(x["total"])) for x in lines]; denominator=sum(weights)
    if denominator <= 0: raise ValueError("Líneas fiscales inválidas")
    allocated=[]; used=Decimal("0")
    for index, line in enumerate(lines):
        part=total-used if index==len(lines)-1 else (total*weights[index]/denominator).quantize(CENT, rounding=ROUND_HALF_UP)
        used += part; taxable,igv,_=split_gross(part,line["tax_rate"]); allocated.append({**line,"taxable":taxable,"igv":igv,"total":part})
    return allocated
