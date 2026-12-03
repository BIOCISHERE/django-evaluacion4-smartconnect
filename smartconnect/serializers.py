from secrets import token_urlsafe

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from rest_framework import serializers

from .models import (
    CredencialRFID,
    DispositivoAcceso,
    Persona,
    PermisoPunto,
    PuntoAcceso,
    RegistroAccesoCanal,
    RegistroAcceso,
    Terreno,
    Usuario,
    VinculoLaboral,
    VinculoVivienda,
    Visita,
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


class CredencialRFIDSerializer(serializers.ModelSerializer):
    class Meta:
        model = CredencialRFID
        fields = ("id", "titular", "uid", "estado")


class DispositivoAccesoSerializer(serializers.ModelSerializer):
    class Meta:
        model = DispositivoAcceso
        fields = ("id", "punto_acceso", "nombre", "activo")

    def validate_punto_acceso(self, value):
        if self.instance and value.pk != self.instance.punto_acceso_id:
            raise serializers.ValidationError(
                "Un lector no puede trasladarse a otro punto; crea uno nuevo."
            )
        return value

    def create(self, validated_data):
        plaintext_key = token_urlsafe(32)
        device = DispositivoAcceso.objects.create(
            **validated_data,
            clave_hash=make_password(plaintext_key),
        )
        self._generated_key = plaintext_key
        self._generated_device_id = device.pk
        return device

    def to_representation(self, instance):
        representation = super().to_representation(instance)
        plaintext_key = getattr(self, "_generated_key", None)
        if plaintext_key and self._generated_device_id == instance.pk:
            representation["clave"] = plaintext_key
        return representation


class UsuarioSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField(required=False, allow_blank=True)
    password = serializers.CharField(
        write_only=True,
        required=False,
        style={"input_type": "password"},
        trim_whitespace=False,
    )
    nombre = serializers.CharField(max_length=100)
    apellido = serializers.CharField(max_length=100)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password"].required = self.instance is None

    def validate_username(self, value):
        user_model = get_user_model()
        usernames = user_model._default_manager.filter(username=value)
        if self.instance:
            usernames = usernames.exclude(pk=self.instance.cuenta_id)
        if usernames.exists():
            raise serializers.ValidationError(
                "Ya existe una cuenta con este nombre de usuario."
            )
        return value

    def validate(self, attrs):
        password = attrs.get("password")
        if password is None:
            return attrs

        user = get_user_model()(
            username=attrs.get(
                "username",
                self.instance.cuenta.get_username() if self.instance else "",
            ),
            email=attrs.get(
                "email",
                self.instance.cuenta.email if self.instance else "",
            ),
            first_name=attrs.get(
                "nombre",
                self.instance.cuenta.first_name if self.instance else "",
            ),
            last_name=attrs.get(
                "apellido",
                self.instance.cuenta.last_name if self.instance else "",
            ),
        )
        try:
            validate_password(password, user=user)
        except DjangoValidationError as error:
            raise serializers.ValidationError(
                {"password": error.messages}
            ) from error
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        password = validated_data.pop("password")
        user = get_user_model()._default_manager.create_user(
            username=validated_data["username"],
            email=validated_data.get("email", ""),
            password=password,
            first_name=validated_data["nombre"],
            last_name=validated_data["apellido"],
        )
        persona = Persona.objects.create(
            nombre=validated_data["nombre"],
            apellido=validated_data["apellido"],
        )
        return Usuario.objects.create(cuenta=user, persona=persona)

    @transaction.atomic
    def update(self, instance, validated_data):
        account = instance.cuenta
        account.username = validated_data.get("username", account.username)
        account.email = validated_data.get("email", account.email)
        account.first_name = validated_data.get("nombre", account.first_name)
        account.last_name = validated_data.get("apellido", account.last_name)
        if "password" in validated_data:
            account.set_password(validated_data["password"])
        account.save()

        persona = instance.persona
        persona.nombre = validated_data.get("nombre", persona.nombre)
        persona.apellido = validated_data.get("apellido", persona.apellido)
        persona.save(update_fields=("nombre", "apellido"))
        return instance

    def to_representation(self, instance):
        return {
            "id": instance.pk,
            "username": instance.cuenta.get_username(),
            "email": instance.cuenta.email,
            "persona": PersonaSerializer(instance.persona).data,
        }


class RegistroSerializer(UsuarioSerializer):
    def to_representation(self, instance):
        representation = super().to_representation(instance)
        representation["id"] = instance.cuenta_id
        return representation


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
        fields = ("id", "terreno", "vivienda", "nombre", "tipo", "uso", "activo")

    def validate(self, attrs):
        _validate_model(PuntoAcceso, self.instance, attrs)
        return attrs


class VinculoLaboralSerializer(serializers.ModelSerializer):
    class Meta:
        model = VinculoLaboral
        fields = ("id", "persona", "terreno", "funcion", "activo")


class PermisoPuntoSerializer(serializers.ModelSerializer):
    id = serializers.SerializerMethodField()

    class Meta:
        model = PermisoPunto
        fields = ("id", "vinculo_laboral", "punto_acceso")

    def get_id(self, instance):
        return f"{instance.vinculo_laboral_id}-{instance.punto_acceso_id}"

    def validate(self, attrs):
        vinculo_laboral = attrs.get(
            "vinculo_laboral",
            self.instance.vinculo_laboral if self.instance else None,
        )
        punto_acceso = attrs.get(
            "punto_acceso",
            self.instance.punto_acceso if self.instance else None,
        )

        if self.instance is None or (
            vinculo_laboral.pk != self.instance.vinculo_laboral_id
            or punto_acceso.pk != self.instance.punto_acceso_id
        ):
            if PermisoPunto.objects.filter(
                vinculo_laboral=vinculo_laboral,
                punto_acceso=punto_acceso,
            ).exists():
                raise serializers.ValidationError(
                    {"non_field_errors": "Ya existe este permiso para el punto."}
                )

        candidate = PermisoPunto(
            vinculo_laboral=vinculo_laboral,
            punto_acceso=punto_acceso,
        )
        try:
            candidate.full_clean(validate_unique=False)
        except DjangoValidationError as error:
            detail = getattr(error, "message_dict", error.messages)
            raise serializers.ValidationError(detail) from error
        return attrs

    @transaction.atomic
    def update(self, instance, validated_data):
        vinculo_laboral = validated_data.get(
            "vinculo_laboral",
            instance.vinculo_laboral,
        )
        punto_acceso = validated_data.get("punto_acceso", instance.punto_acceso)
        if (
            vinculo_laboral.pk == instance.vinculo_laboral_id
            and punto_acceso.pk == instance.punto_acceso_id
        ):
            return instance

        instance.delete()
        return PermisoPunto.objects.create(
            vinculo_laboral=vinculo_laboral,
            punto_acceso=punto_acceso,
        )


class VinculoViviendaSerializer(serializers.ModelSerializer):
    id = serializers.SerializerMethodField()

    class Meta:
        model = VinculoVivienda
        fields = ("id", "persona", "vivienda", "rol")

    def get_id(self, instance):
        return f"{instance.persona_id}-{instance.vivienda_id}"

    def validate(self, attrs):
        if self.instance:
            for field in ("persona", "vivienda"):
                related_object = attrs.get(field)
                if (
                    related_object
                    and getattr(self.instance, f"{field}_id") != related_object.pk
                ):
                    raise serializers.ValidationError(
                        {field: "No se puede cambiar porque forma parte de la clave."}
                    )
        elif "persona" in attrs and "vivienda" in attrs:
            if VinculoVivienda.objects.filter(
                persona=attrs["persona"],
                vivienda=attrs["vivienda"],
            ).exists():
                raise serializers.ValidationError(
                    {"non_field_errors": "Ya existe este vínculo de vivienda."}
                )

        _validate_model(VinculoVivienda, self.instance, attrs)
        return attrs


class VisitaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Visita
        fields = (
            "id",
            "visitante",
            "vivienda_destino",
            "registrada_por",
            "fecha_hora_registro",
            "fecha_hora_salida",
        )


class RegistroAccesoSerializer(serializers.ModelSerializer):
    class Meta:
        model = RegistroAcceso
        fields = (
            "id",
            "punto_acceso",
            "fecha_hora",
            "canal",
            "resultado",
            "persona",
            "credencial",
            "uid_recibido",
            "dispositivo",
            "visita",
            "autorizado_por",
            "motivo_denegacion",
        )

    def validate(self, attrs):
        _validate_model(RegistroAcceso, self.instance, attrs)
        return attrs


class SolicitudAccesoSerializer(serializers.Serializer):
    punto_acceso = serializers.PrimaryKeyRelatedField(
        queryset=PuntoAcceso.objects.all()
    )
    dispositivo = serializers.PrimaryKeyRelatedField(
        queryset=DispositivoAcceso.objects.all(),
        required=False,
    )
    canal = serializers.ChoiceField(choices=RegistroAccesoCanal.choices)
    uid_recibido = serializers.CharField(max_length=100, required=False)
    proximidad_confirmada = serializers.BooleanField(required=False)

    def validate(self, attrs):
        canal = attrs["canal"]
        if canal == RegistroAccesoCanal.RFID:
            if not attrs.get("uid_recibido"):
                raise serializers.ValidationError(
                    {"uid_recibido": "Este campo es obligatorio para RFID."}
                )
            if "proximidad_confirmada" in attrs:
                raise serializers.ValidationError(
                    {
                        "proximidad_confirmada": (
                            "Este campo solo se utiliza en solicitudes desde la app."
                        )
                    }
                )
            if "dispositivo" not in attrs:
                raise serializers.ValidationError(
                    {"dispositivo": "Indica el lector RFID que envía la solicitud."}
                )
        else:
            if "uid_recibido" in attrs:
                raise serializers.ValidationError(
                    {"uid_recibido": "No se utiliza UID en solicitudes desde la app."}
                )
            if "proximidad_confirmada" not in attrs:
                raise serializers.ValidationError(
                    {
                        "proximidad_confirmada": (
                            "Indica el resultado de la simulación de proximidad."
                        )
                    }
                )
            if "dispositivo" in attrs:
                raise serializers.ValidationError(
                    {"dispositivo": "La aplicación no utiliza un lector RFID."}
                )
        return attrs


class IntentoAccesoSerializer(serializers.Serializer):
    acceso = serializers.IntegerField(min_value=1)

    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            unexpected = set(data.keys()) - set(self.fields)
            if unexpected:
                raise serializers.ValidationError(
                    {
                        field: "Este campo no está permitido."
                        for field in sorted(unexpected)
                    }
                )
        return super().to_internal_value(data)
