from django.contrib.auth.hashers import check_password
from django.contrib.auth.models import AnonymousUser
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated
from rest_framework.permissions import BasePermission

from .models import DispositivoAcceso


class DispositivoAuthentication(BaseAuthentication):
    """Autentica al lector RFID simulado con los encabezados X-Device-Id y X-Device-Key.

    No acepta JWT: un residente no puede usar su token para enviar el UID de otra persona.
    """

    def authenticate(self, request):
        device_id = request.headers.get("X-Device-Id")
        device_key = request.headers.get("X-Device-Key")
        if not device_id and not device_key:
            return None
        if not device_id or not device_key or not device_id.isdigit():
            raise AuthenticationFailed("Credenciales del lector no válidas.")

        device = (
            DispositivoAcceso.objects.select_related("punto_acceso")
            .filter(pk=int(device_id), activo=True)
            .first()
        )
        if device is None or not check_password(device_key, device.clave_hash):
            raise AuthenticationFailed("Credenciales del lector no válidas.")
        return AnonymousUser(), device

    def authenticate_header(self, request):
        return 'Device realm="lector"'


class EsDispositivoAutenticado(BasePermission):
    def has_permission(self, request, view):  # pyright: ignore[reportIncompatibleMethodOverride]
        if not isinstance(request.auth, DispositivoAcceso):
            raise NotAuthenticated(
                "El lector debe enviar los encabezados X-Device-Id y X-Device-Key."
            )
        return True
