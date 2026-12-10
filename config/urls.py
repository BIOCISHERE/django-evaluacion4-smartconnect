from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from smartconnect.views import (
    CambioDuracionInvitacionViewSet,
    AccesoInvitacionView,
    AccesoMovilView,
    AccesoUIDView,
    CredencialRFIDViewSet,
    DispositivoAccesoViewSet,
    InfoView,
    InvitacionViewSet,
    PersonaViewSet,
    PermisoPuntoViewSet,
    PuntoAccesoViewSet,
    RegistroAccesoViewSet,
    RegistroView,
    TerrenoViewSet,
    UsuarioViewSet,
    VinculoLaboralViewSet,
    VinculoViviendaViewSet,
    ViviendaViewSet,
)

router = DefaultRouter()
router.register("personas", PersonaViewSet, basename="persona")
router.register("credenciales-rfid", CredencialRFIDViewSet, basename="credencial-rfid")
router.register(
    "dispositivos-acceso",
    DispositivoAccesoViewSet,
    basename="dispositivo-acceso",
)
router.register("usuarios", UsuarioViewSet, basename="usuario")
router.register("terrenos", TerrenoViewSet, basename="terreno")
router.register("viviendas", ViviendaViewSet, basename="vivienda")
router.register("puntos-acceso", PuntoAccesoViewSet, basename="punto-acceso")
router.register("permisos-punto", PermisoPuntoViewSet, basename="permiso-punto")
router.register("vinculos-laborales", VinculoLaboralViewSet, basename="vinculo-laboral")
router.register(
    "vinculos-vivienda",
    VinculoViviendaViewSet,
    basename="vinculo-vivienda",
)
router.register("invitaciones", InvitacionViewSet, basename="invitacion")
router.register("cambios-duracion", CambioDuracionInvitacionViewSet, basename="cambio-duracion")
router.register("registros-acceso", RegistroAccesoViewSet, basename="registro-acceso")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/info/", InfoView.as_view(), name="info"),
    path("api/registro/", RegistroView.as_view(), name="registro"),
    path("api/accesos/uid/", AccesoUIDView.as_view(), name="acceso-uid"),
    path("api/accesos/invitacion/", AccesoInvitacionView.as_view(), name="acceso-invitacion"),
    path("api/accesos/movil/", AccesoMovilView.as_view(), name="acceso-movil"),
    path("api/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/", include(router.urls)),
]

# Errores en JSON cuando DEBUG=False (ver smartconnect/errors.py).
handler400 = "smartconnect.errors.error_400"
handler403 = "smartconnect.errors.error_403"
handler404 = "smartconnect.errors.error_404"
handler500 = "smartconnect.errors.error_500"
