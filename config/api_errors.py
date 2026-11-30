"""One error envelope for the whole API: {"detail", "code", "errors"?}."""
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_handler


def exception_handler(exc, context):
    response = drf_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, exceptions.ValidationError):
        errors = exc.detail
        if not isinstance(errors, dict):
            errors = {"non_field_errors": errors}
        flat = {k: [str(e) for e in (v if isinstance(v, list) else [v])] for k, v in errors.items()}
        first = next(iter(flat.values()), ["Invalid request."])[0]
        return Response({"detail": first, "code": "validation_error", "errors": flat}, status=400)
    code = getattr(exc, "default_code", "error")
    data = response.data if isinstance(response.data, dict) else {}
    headers = {k: v for k, v in response.items() if k.lower() == "www-authenticate"}
    return Response({"detail": str(data.get("detail", exc)), "code": code},
                    status=response.status_code, headers=headers)
