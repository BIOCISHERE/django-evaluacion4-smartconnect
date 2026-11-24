from rest_framework.viewsets import ModelViewSet

from .models import Persona
from .serializers import PersonaSerializer


class PersonaViewSet(ModelViewSet):
    queryset = Persona.objects.order_by("id")
    serializer_class = PersonaSerializer
