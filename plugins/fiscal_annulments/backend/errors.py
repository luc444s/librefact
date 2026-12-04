class AnnulmentError(ValueError):
    code = "ANNULMENT_INVALID"


class AnnulmentNotFound(AnnulmentError):
    code = "ANNULMENT_NOT_FOUND"


class AnnulmentConflict(AnnulmentError):
    code = "ANNULMENT_CONFLICT"
