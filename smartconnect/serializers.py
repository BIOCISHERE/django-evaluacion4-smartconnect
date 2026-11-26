from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from .models import (
    Persona,
    PuntoAcceso,
    Terreno,
    Usuario,
    VinculoLaboral,
    Vivienda,
)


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


class RegistroSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField(required=False, allow_blank=True)
    password = serializers.CharField(
        write_only=True,
        style={"input_type": "password"},
        trim_whitespace=False,
    )
    nombre = serializers.CharField(max_length=100)
    apellido = serializers.CharField(max_length=100)

    def validate_username(self, value):
        user_model = get_user_model()
        if user_model._default_manager.filter(username=value).exists():
            raise serializers.ValidationError(
                "Ya existe una cuenta con este nombre de usuario."
            )
        return value

    def validate(self, attrs):
        user = get_user_model()(
            username=attrs["username"],
            email=attrs.get("email", ""),
            first_name=attrs["nombre"],
            last_name=attrs["apellido"],
        )
        try:
            validate_password(attrs["password"], user=user)
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                {"password": error.messages}
            ) from error
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        user = get_user_model()._default_manager.create_user(
            username=validated_data["username"],
            email=validated_data.get("email", ""),
            password=validated_data["password"],
            first_name=validated_data["nombre"],
            last_name=validated_data["apellido"],
        )
        persona = Persona.objects.create(
            nombre=validated_data["nombre"],
            apellido=validated_data["apellido"],
        )
        return Usuario.objects.create(cuenta=user, persona=persona)

    def to_representation(self, instance):
        return {
            "id": instance.cuenta_id,
            "username": instance.cuenta.get_username(),
            "email": instance.cuenta.email,
            "persona": PersonaSerializer(instance.persona).data,
        }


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
