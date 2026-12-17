from rest_framework.exceptions import APIException


class Conflict(APIException):
    """HTTP 409 with a machine-readable `code` and optional extra payload (e.g. duplicate matches)."""

    status_code = 409
    default_detail = "Conflict."
    default_code = "conflict"

    def __init__(self, code, detail, **extra):
        self.detail = {"code": code, "detail": detail, **extra}


class Invalid(APIException):
    """HTTP 400 with a machine-readable `code` (and the offending `field`, if any)."""

    status_code = 400
    default_detail = "Invalid request."
    default_code = "invalid"

    def __init__(self, code, detail, field=None, **extra):
        self.detail = {"code": code, "detail": detail, **({"field": field} if field else {}), **extra}
