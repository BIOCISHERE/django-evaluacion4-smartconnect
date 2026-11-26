from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from inventory.views import EquipmentViewSet
from smartconnect.views import (
    PersonaViewSet,
    PuntoAccesoViewSet,
    RegistroView,
    TerrenoViewSet,
    VinculoLaboralViewSet,
    ViviendaViewSet,
)

router = DefaultRouter()
router.register("equipos", EquipmentViewSet, basename="equipment")
router.register("personas", PersonaViewSet, basename="persona")
router.register("terrenos", TerrenoViewSet, basename="terreno")
router.register("viviendas", ViviendaViewSet, basename="vivienda")
router.register("puntos-acceso", PuntoAccesoViewSet, basename="punto-acceso")
router.register("vinculos-laborales", VinculoLaboralViewSet, basename="vinculo-laboral")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/registro/", RegistroView.as_view(), name="registro"),
    path("api/token/", TokenObtainPairView.as_view(), name="token_obtain_pair"),
    path("api/token/refresh/", TokenRefreshView.as_view(), name="token_refresh"),
    path("api/", include(router.urls)),
]
