from django.conf import settings
from rest_framework.throttling import SimpleRateThrottle


class CanjeQrThrottle(SimpleRateThrottle):
    """Limita los intentos del canje público de QR por IP.

    La tasa se lee de settings.CANJE_QR_RATE (por ejemplo "10/minute") en cada
    solicitud, para poder ajustarla por entorno. Al superarla responde 429.
    """

    scope = "canje_qr"

    def get_rate(self):
        return settings.CANJE_QR_RATE

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}
