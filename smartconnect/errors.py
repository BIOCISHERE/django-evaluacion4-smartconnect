"""Respuestas de error en JSON para las rutas que no pasan por DRF.

Django usa estos handlers solo con DEBUG=False (en producción). Con DEBUG=True
sigue mostrando sus páginas de depuración en HTML.
"""

from django.http import JsonResponse


def _error(request, status, detail):
    return JsonResponse(
        {"detail": detail, "status_code": status, "path": request.path},
        status=status,
        json_dumps_params={"ensure_ascii": False},
    )


def error_400(request, exception=None):
    return _error(request, 400, "Solicitud inválida.")


def error_403(request, exception=None):
    return _error(request, 403, "No tiene permiso para realizar esta acción.")


def error_404(request, exception=None):
    return _error(request, 404, "Recurso no encontrado.")


def error_500(request):
    return _error(request, 500, "Error interno del servidor.")
