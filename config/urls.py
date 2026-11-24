from django.contrib import admin
from django.urls import include, path
from rest_framework.routers import DefaultRouter
from inventory.views import EquipmentViewSet
from smartconnect.views import PersonaViewSet

router = DefaultRouter()
router.register("equipos", EquipmentViewSet, basename="equipment")
router.register("personas", PersonaViewSet, basename="persona")

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include(router.urls)),
]
