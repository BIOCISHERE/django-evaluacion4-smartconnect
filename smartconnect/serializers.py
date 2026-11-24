from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .models import Persona, PuntoAcceso, Terreno, VinculoLaboral, Vivienda


def _validate_model(model, instance, attrs):
    candidate = instance or model()
    for field, value in attrs.items():
        setattr(candidate, field, value)
    try:
        candidate.full_clean(validate_unique=False)
    except DjangoValidationError as error:
        detail = getattr(error, "message_dict", error.messages)
        raise serializers.ValidationError(detail) from error


class PersonaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Persona
        fields = ("id", "nombre", "apellido")


class TerrenoSerializer(serializers.ModelSerializer):
    class Meta:
        model = Terreno
        fields = ("id", "nombre", "administrador")


class ViviendaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vivienda
        fields = ("id", "terreno", "identificador", "tipo")

    def validate(self, attrs):
        _validate_model(Vivienda, self.instance, attrs)
        return attrs


class PuntoAccesoSerializer(serializers.ModelSerializer):
    class Meta:
        model = PuntoAcceso
        fields = ("id", "terreno", "vivienda", "nombre", "tipo", "uso")

    def validate(self, attrs):
        _validate_model(PuntoAcceso, self.instance, attrs)
        return attrs


class VinculoLaboralSerializer(serializers.ModelSerializer):
    class Meta:
        model = VinculoLaboral
        fields = ("id", "persona", "terreno", "funcion", "activo")
