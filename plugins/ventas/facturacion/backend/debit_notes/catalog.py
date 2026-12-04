CATALOG_VERSION = "10-v1"
REASONS = {"01": ("INTERESES POR MORA", "PROPORTIONAL_GLOBAL"), "02": ("AUMENTO EN EL VALOR", "GLOBAL_OR_LINES"), "03": ("PENALIDADES U OTROS CONCEPTOS", "PROPORTIONAL_GLOBAL")}
def reason_rule(code: str):
    try: return REASONS[code]
    except KeyError as exc: raise ValueError("Motivo Catálogo 10 no vigente") from exc
