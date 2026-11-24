from django.db.models.deletion import ProtectedError
from rest_framework.exceptions import APIException
from rest_framework.viewsets import ModelViewSet

from .models import Persona, PuntoAcceso, Terreno, VinculoLaboral, Vivienda
from .serializers import (
    PersonaSerializer,
    PuntoAccesoSerializer,
    TerrenoSerializer,
    VinculoLaboralSerializer,
    ViviendaSerializer,
)


class ProtectedDeleteConflict(APIException):
    status_code = 409
    default_detail = "No se puede eliminar el registro porque tiene relaciones activas."
    default_code = "protected"


class ProtectedDeleteModelViewSet(ModelViewSet):
    def perform_destroy(self, instance):
        try:
            instance.delete()
        except ProtectedError as error:
            raise ProtectedDeleteConflict() from error


class PersonaViewSet(ProtectedDeleteModelViewSet):
    queryset = Persona.objects.order_by("id")
    serializer_class = PersonaSerializer


class TerrenoViewSet(ProtectedDeleteModelViewSet):
    queryset = Terreno.objects.order_by("id")
    serializer_class = TerrenoSerializer


class ViviendaViewSet(ProtectedDeleteModelViewSet):
    queryset = Vivienda.objects.order_by("id")
    serializer_class = ViviendaSerializer


class PuntoAccesoViewSet(ProtectedDeleteModelViewSet):
    queryset = PuntoAcceso.objects.order_by("id")
    serializer_class = PuntoAccesoSerializer


class VinculoLaboralViewSet(ProtectedDeleteModelViewSet):
    queryset = VinculoLaboral.objects.order_by("id")
    serializer_class = VinculoLaboralSerializer
