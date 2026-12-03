from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from inventory.views import EquipmentViewSet
from smartconnect.views import (
    CredencialRFIDViewSet,
    DispositivoAccesoViewSet,
    IntentoAccesoView,
    PersonaViewSet,
    PermisoPuntoViewSet,
    PuntoAccesoViewSet,
    RegistroAccesoViewSet,
    RegistroView,
    SolicitudAccesoView,
    TerrenoViewSet,
    UsuarioViewSet,
    VinculoLaboralViewSet,
    VinculoViviendaViewSet,
    VisitaViewSet,
    ViviendaViewSet,
)

router = DefaultRouter()
router.register("equipos", EquipmentViewSet, basename="equipment")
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
router.register("visitas", VisitaViewSet, basename="visita")
router.register("registros-acceso", RegistroAccesoViewSet, basename="registro-acceso")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/registro/", RegistroView.as_view(), name="registro"),
    path(
        "api/solicitudes-acceso/",
        SolicitudAccesoView.as_view(),
        name="solicitud-acceso",
    ),
    path(
        "api/intentos-acceso/",
        IntentoAccesoView.as_view(),
        name="intento-acceso",
    ),
    path("api/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/", include(router.urls)),
]
