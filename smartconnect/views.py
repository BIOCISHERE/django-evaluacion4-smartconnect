from secrets import token_urlsafe
from typing import Literal, TypedDict, cast

from django.contrib.auth.hashers import check_password, make_password
from django.db import transaction
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    NotAuthenticated,
    PermissionDenied,
)
from rest_framework.generics import CreateAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet, ReadOnlyModelViewSet

from .models import (
    CredencialRFID,
    DispositivoAcceso,
    Persona,
    PermisoPunto,
    PuntoAcceso,
    RegistroAccesoCanal,
    RegistroAccesoResultado,
    RegistroAcceso,
    Terreno,
    Usuario,
    VinculoVivienda,
    VinculoLaboral,
    Visita,
    Vivienda,
)
from .permissions import ScopedResourcePermission, can_manage_resource, scoped_queryset
from .serializers import (
    CredencialRFIDSerializer,
    DispositivoAccesoSerializer,
    IntentoAccesoSerializer,
    PersonaSerializer,
    PermisoPuntoSerializer,
    PuntoAccesoSerializer,
    RegistroAccesoSerializer,
    RegistroSerializer,
    SolicitudAccesoSerializer,
    TerrenoSerializer,
    UsuarioSerializer,
    VinculoLaboralSerializer,
    VinculoViviendaSerializer,
    VisitaSerializer,
    ViviendaSerializer,
)


class _AccessRequestBase(TypedDict):
    punto_acceso: PuntoAcceso


class _RFIDAccessRequest(_AccessRequestBase):
    canal: Literal["rfid"]
    dispositivo: DispositivoAcceso
    uid_recibido: str


class _AppAccessRequest(_AccessRequestBase):
    canal: Literal["app"]
    proximidad_confirmada: bool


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


class ScopedModelViewSet(ProtectedDeleteModelViewSet):
    permission_classes = [ScopedResourcePermission]

    def get_queryset(self):
        return scoped_queryset(super().get_queryset(), self.request.user)

    def perform_create(self, serializer):
        if not can_manage_resource(
            self.request.user,
            self.get_queryset().model,
            attrs=serializer.validated_data,
        ):
            raise PermissionDenied("No tienes permisos para administrar este recurso.")
        serializer.save()

    def perform_update(self, serializer):
        if not can_manage_resource(
            self.request.user,
            self.get_queryset().model,
            attrs=serializer.validated_data,
            instance=serializer.instance,
        ):
            raise PermissionDenied("No tienes permisos para administrar este recurso.")
        serializer.save()


class CompositeKeyModelViewSet(ScopedModelViewSet):
    lookup_value_regex = r"\d+-\d+"
    composite_lookup_fields = ()

    def get_object(self):
        queryset = self.filter_queryset(self.get_queryset())
        lookup_values = self.kwargs["pk"].split("-")
        lookup = dict(zip(self.composite_lookup_fields, lookup_values))
        instance = get_object_or_404(queryset, **lookup)
        self.check_object_permissions(self.request, instance)
        return instance


class RegistroView(CreateAPIView):
    serializer_class = RegistroSerializer
    permission_classes = [AllowAny]
    authentication_classes = []


class SolicitudAccesoView(APIView):
    permission_classes = [AllowAny]

    def post(self, request: Request) -> Response:
        request_serializer = SolicitudAccesoSerializer(data=request.data)
        request_serializer.is_valid(raise_exception=True)
        data = cast(
            _RFIDAccessRequest | _AppAccessRequest,
            request_serializer.validated_data,
        )
        point = data["punto_acceso"]
        if not point.activo:
            raise PermissionDenied("El punto de acceso está deshabilitado.")
        channel = data["canal"]
        now = timezone.now()
        credential = None
        device = None
        person = None
        visit = None
        authorized_by = None
        reason = None
        received_uid = None

        if data["canal"] == "rfid":
            device = data["dispositivo"]
            supplied_key = request.headers.get("X-Device-Key")
            if (
                not device.activo
                or not supplied_key
                or not check_password(supplied_key, device.clave_hash)
            ):
                raise AuthenticationFailed("Credenciales del lector no válidas.")
            if device.punto_acceso.pk != point.pk:
                raise PermissionDenied(
                    "El lector no está asignado al punto de acceso solicitado."
                )
            uid = data["uid_recibido"]
            received_uid = uid
            credential = (
                CredencialRFID.objects.select_related("titular")
                .filter(uid=uid)
                .first()
            )
            if credential is None:
                reason = "Credencial no reconocida."
            else:
                person = credential.titular
                if credential.estado.strip().casefold() != "activa":
                    reason = "Credencial inactiva."
        else:
            if not request.user.is_authenticated:
                raise NotAuthenticated(
                    "La aplicación debe autenticarse con un token JWT."
                )
            profile = Usuario.objects.select_related("persona").filter(
                cuenta=request.user
            ).first()
            if profile is None:
                reason = "La cuenta no está vinculada a una persona."
            else:
                person = profile.persona
                if not data["proximidad_confirmada"]:
                    reason = "La simulación indica que la persona está fuera de rango."

        if reason is None and person is None:
            reason = "No se pudo identificar a la persona solicitante."
        elif reason is None:
            allowed, visit = self._is_authorized(person, point, now)
            if not allowed:
                reason = "La persona no tiene autorización para este punto."
            elif visit is not None:
                authorized_by = visit.registrada_por

        record = RegistroAcceso.objects.create(
            punto_acceso=point,
            fecha_hora=now,
            canal=channel,
            resultado=(
                RegistroAccesoResultado.PERMITIDO
                if reason is None
                else RegistroAccesoResultado.DENEGADO
            ),
            persona=person,
            credencial=credential,
            uid_recibido=received_uid,
            dispositivo=device,
            visita=visit,
            autorizado_por=authorized_by,
            motivo_denegacion=reason,
        )
        return Response(
            RegistroAccesoSerializer(record).data,
            status=status.HTTP_201_CREATED,
        )

    @staticmethod
    def _is_authorized(person, point, now):
        housing_links = VinculoVivienda.objects.filter(
            persona=person,
            vivienda__terreno_id=point.terreno_id,
        )
        if point.vivienda_id:
            if housing_links.filter(vivienda_id=point.vivienda_id).exists():
                return True, None
        elif housing_links.exists():
            return True, None

        employment_permission = VinculoLaboral.objects.filter(
            persona=person,
            terreno_id=point.terreno_id,
            activo=True,
            permisos_punto__punto_acceso=point,
        ).exists()
        if employment_permission:
            return True, None

        visits = Visita.objects.filter(
            visitante=person,
            vivienda_destino__terreno_id=point.terreno_id,
            fecha_hora_registro__lte=now,
            fecha_hora_salida__isnull=True,
        )
        if point.vivienda_id:
            visits = visits.filter(vivienda_destino_id=point.vivienda_id)
        visit = visits.select_related("registrada_por").order_by(
            "-fecha_hora_registro"
        ).first()
        if visit is not None:
            return True, visit
        return False, None


class AccessHistoryPagination(PageNumberPagination):
    page_size = 10


def _access_history_queryset(user, query_params):
    queryset = RegistroAcceso.objects.select_related(
        "punto_acceso",
        "persona",
        "credencial",
        "dispositivo",
        "visita",
        "autorizado_por",
    )
    queryset = scoped_queryset(queryset, user)
    id_filters = {
        "persona": "persona_id",
        "terreno": "punto_acceso__terreno_id",
        "punto_acceso": "punto_acceso_id",
        "acceso": "punto_acceso_id",
    }
    for parameter, field in id_filters.items():
        value = query_params.get(parameter)
        if value is not None:
            parsed_value = serializers.IntegerField(min_value=1).run_validation(
                value
            )
            queryset = queryset.filter(**{field: parsed_value})

    result = query_params.get("resultado")
    if result is not None:
        result = serializers.ChoiceField(
            choices=RegistroAccesoResultado.choices
        ).run_validation(result)
        queryset = queryset.filter(resultado=result)

    date_filters = {
        "desde": "fecha_hora__gte",
        "hasta": "fecha_hora__lte",
    }
    for parameter, field in date_filters.items():
        value = query_params.get(parameter)
        if value is not None:
            parsed_value = serializers.DateTimeField().run_validation(value)
            queryset = queryset.filter(**{field: parsed_value})

    return queryset.order_by("-fecha_hora", "-id")


class IntentoAccesoView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request: Request) -> Response:
        queryset = _access_history_queryset(request.user, request.query_params)
        paginator = AccessHistoryPagination()
        page = paginator.paginate_queryset(queryset, request, view=self)
        data = RegistroAccesoSerializer(page, many=True).data
        return paginator.get_paginated_response(data)

    def post(self, request: Request) -> Response:
        request_serializer = IntentoAccesoSerializer(data=request.data)
        request_serializer.is_valid(raise_exception=True)
        profile = Usuario.objects.select_related("persona").filter(
            cuenta=request.user
        ).first()
        if profile is None:
            raise PermissionDenied("La cuenta no está vinculada a una persona.")

        point = get_object_or_404(
            PuntoAcceso.objects.select_related("terreno", "vivienda"),
            pk=request_serializer.validated_data["acceso"],
        )
        if not point.activo:
            raise PermissionDenied("El punto de acceso está deshabilitado.")

        now = timezone.now()
        allowed, visit = SolicitudAccesoView._is_authorized(
            profile.persona,
            point,
            now,
        )
        reason = (
            None
            if allowed
            else "La persona no tiene autorización para este punto."
        )
        record = RegistroAcceso.objects.create(
            punto_acceso=point,
            fecha_hora=now,
            canal=RegistroAccesoCanal.APP,
            resultado=(
                RegistroAccesoResultado.PERMITIDO
                if allowed
                else RegistroAccesoResultado.DENEGADO
            ),
            persona=profile.persona,
            visita=visit,
            autorizado_por=visit.registrada_por if visit else None,
            motivo_denegacion=reason,
        )
        return Response(
            RegistroAccesoSerializer(record).data,
            status=status.HTTP_201_CREATED,
        )


class PersonaViewSet(ScopedModelViewSet):
    queryset = Persona.objects.order_by("id")
    serializer_class = PersonaSerializer


class CredencialRFIDViewSet(ScopedModelViewSet):
    queryset = CredencialRFID.objects.select_related("titular").order_by("id")
    serializer_class = CredencialRFIDSerializer


class UsuarioViewSet(ProtectedDeleteModelViewSet):
    queryset = Usuario.objects.select_related("cuenta", "persona").order_by("id")
    serializer_class = UsuarioSerializer
    permission_classes = [IsAdminUser]

    @transaction.atomic
    def perform_destroy(self, instance):
        try:
            instance.cuenta.delete()
            instance.persona.delete()
        except ProtectedError as error:
            raise ProtectedDeleteConflict() from error


class TerrenoViewSet(ScopedModelViewSet):
    queryset = Terreno.objects.order_by("id")
    serializer_class = TerrenoSerializer


class ViviendaViewSet(ScopedModelViewSet):
    queryset = Vivienda.objects.order_by("id")
    serializer_class = ViviendaSerializer


class PuntoAccesoViewSet(ScopedModelViewSet):
    queryset = PuntoAcceso.objects.order_by("id")
    serializer_class = PuntoAccesoSerializer


class VisitaViewSet(ScopedModelViewSet):
    queryset = Visita.objects.select_related(
        "visitante",
        "vivienda_destino",
        "registrada_por",
    ).order_by("id")
    serializer_class = VisitaSerializer

    def perform_create(self, serializer):
        if self.request.user.is_staff:
            return super().perform_create(serializer)

        if not can_manage_resource(
            self.request.user,
            self.get_queryset().model,
            attrs=serializer.validated_data,
        ):
            raise PermissionDenied("No tienes permisos para administrar esta visita.")
        profile = Usuario.objects.get(cuenta=self.request.user)
        serializer.save(registrada_por=profile)

    def perform_update(self, serializer):
        if self.request.user.is_staff:
            return super().perform_update(serializer)

        if not can_manage_resource(
            self.request.user,
            self.get_queryset().model,
            attrs=serializer.validated_data,
            instance=serializer.instance,
        ):
            raise PermissionDenied("No tienes permisos para administrar esta visita.")
        serializer.save(registrada_por=serializer.instance.registrada_por)


class RegistroAccesoViewSet(ReadOnlyModelViewSet):
    queryset = RegistroAcceso.objects.select_related(
        "punto_acceso",
        "persona",
        "credencial",
        "dispositivo",
        "visita",
        "autorizado_por",
    ).order_by("id")
    serializer_class = RegistroAccesoSerializer
    permission_classes = [ScopedResourcePermission]

    def get_queryset(self):
        return _access_history_queryset(self.request.user, self.request.query_params)


class PermisoPuntoViewSet(CompositeKeyModelViewSet):
    queryset = PermisoPunto.objects.order_by("vinculo_laboral_id", "punto_acceso_id")
    serializer_class = PermisoPuntoSerializer
    composite_lookup_fields = ("vinculo_laboral_id", "punto_acceso_id")


class VinculoLaboralViewSet(ScopedModelViewSet):
    queryset = VinculoLaboral.objects.order_by("id")
    serializer_class = VinculoLaboralSerializer


class VinculoViviendaViewSet(CompositeKeyModelViewSet):
    queryset = VinculoVivienda.objects.order_by("persona_id", "vivienda_id")
    serializer_class = VinculoViviendaSerializer
    composite_lookup_fields = ("persona_id", "vivienda_id")


class DispositivoAccesoViewSet(ProtectedDeleteModelViewSet):
    queryset = DispositivoAcceso.objects.select_related(
        "punto_acceso"
    ).order_by("id")
    serializer_class = DispositivoAccesoSerializer
    permission_classes = [IsAdminUser]

    @action(detail=True, methods=("post",), url_path="rotar-clave")
    def rotar_clave(self, request, pk=None):
        device = get_object_or_404(
            self.filter_queryset(self.get_queryset()),
            pk=pk,
        )
        self.check_object_permissions(request, device)
        plaintext_key = token_urlsafe(32)
        device.clave_hash = make_password(plaintext_key)
        device.save(update_fields=("clave_hash",))
        return Response({"id": device.pk, "clave": plaintext_key})
