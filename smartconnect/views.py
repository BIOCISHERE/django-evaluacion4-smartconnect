from io import BytesIO
from secrets import token_urlsafe

import segno

from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.http import HttpResponse
from django.db.models.deletion import ProtectedError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError
from rest_framework.filters import BaseFilterBackend
from rest_framework.generics import CreateAPIView
from rest_framework.permissions import AllowAny, IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework import serializers, status
from rest_framework.request import Request
from rest_framework.views import APIView
from rest_framework import mixins
from rest_framework.viewsets import GenericViewSet, ModelViewSet, ReadOnlyModelViewSet

from .models import (
    CambioDuracionAlcance,
    CambioDuracionInvitacion,
    CredencialRFID,
    DispositivoAcceso,
    Invitacion,
    InvitacionEstado,
    Persona,
    PermisoPunto,
    CredencialRFIDEstado,
    PuntoAcceso,
    RegistroAccesoMedio,
    RegistroAccesoResultado,
    RegistroAcceso,
    Terreno,
    Usuario,
    VinculoVivienda,
    VinculoLaboral,
    Vivienda,
)
from .authentication import DispositivoAuthentication, EsDispositivoAutenticado
from .pagination import StableOrderingFilter
from .throttles import CanjeQrThrottle
from .permissions import (
    ScopedResourcePermission,
    can_manage_resource,
    persona_de,
    puntos_invitables,
    scoped_queryset,
)
from .serializers import (
    CambioDuracionInvitacionSerializer,
    CredencialRFIDSerializer,
    DuracionSerializer,
    AccesoInvitacionSerializer,
    AccesoMovilSerializer,
    AccesoUIDSerializer,
    DispositivoAccesoSerializer,
    InvitacionSerializer,
    PersonaSerializer,
    PermisoPuntoSerializer,
    PuntoAccesoSerializer,
    RegistroAccesoSerializer,
    RegistroSerializer,
    TerrenoSerializer,
    UsuarioSerializer,
    VinculoLaboralSerializer,
    VinculoViviendaSerializer,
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


MOTIVO_RESIDENTE_VIVIENDA = "Residente vinculado a la vivienda del acceso."
MOTIVO_RESIDENTE_COMUN = "Residente del terreno en un acceso común."
MOTIVO_TRABAJADOR = "Trabajador con permiso vigente para el acceso."
MOTIVO_SIN_PERMISO = "La persona no tiene autorización para este acceso."
MOTIVO_ACCESO_DESHABILITADO = "El acceso está deshabilitado."
MOTIVO_UID_DESCONOCIDO = "Credencial no reconocida."
MOTIVO_CREDENCIAL_BLOQUEADA = "Credencial bloqueada."
MOTIVO_FUERA_DE_RANGO = "La simulación indica que la persona está fuera de rango."
MOTIVO_INVITACION_VIGENTE = "Invitación vigente"
MOTIVO_QR_DESCONOCIDO = "Código QR no reconocido."
MOTIVO_QR_OTRO_ACCESO = "La invitación no corresponde a este acceso."
MOTIVO_QR_REVOCADA = "Invitación revocada."
MOTIVO_QR_UTILIZADA = "Invitación ya utilizada."
MOTIVO_QR_VENCIDA = "Invitación vencida."
MOTIVO_QR_SIN_AUTORIDAD = "El solicitante ya no puede autorizar este acceso."


def evaluar_autorizacion(person, point):
    """Devuelve (permitido, motivo) para una persona y un acceso."""
    housing_links = VinculoVivienda.objects.filter(
        persona=person,
        vivienda__terreno_id=point.terreno_id,
    )
    if point.vivienda_id:
        if housing_links.filter(vivienda_id=point.vivienda_id).exists():
            return True, MOTIVO_RESIDENTE_VIVIENDA
    elif housing_links.exists():
        return True, MOTIVO_RESIDENTE_COMUN

    employment_permission = VinculoLaboral.objects.filter(
        persona=person,
        terreno_id=point.terreno_id,
        activo=True,
        permisos_punto__punto_acceso=point,
    ).exists()
    if employment_permission:
        return True, MOTIVO_TRABAJADOR
    return False, MOTIVO_SIN_PERMISO


def registrar_intento(
    *,
    point,
    medio,
    person=None,
    credential=None,
    received_uid=None,
    device=None,
    denial_reason=None,
):
    """Evalúa el acceso, guarda el intento con la hora del servidor y lo devuelve."""
    now = timezone.now()
    if denial_reason is None and not point.activo:
        denial_reason = MOTIVO_ACCESO_DESHABILITADO
    if denial_reason is None:
        allowed, reason = evaluar_autorizacion(person, point)
    else:
        allowed, reason = False, denial_reason

    return RegistroAcceso.objects.create(
        punto_acceso=point,
        fecha_hora=now,
        medio=medio,
        resultado=(
            RegistroAccesoResultado.PERMITIDO
            if allowed
            else RegistroAccesoResultado.DENEGADO
        ),
        motivo=reason,
        persona=person,
        credencial=credential,
        uid_recibido=received_uid,
        dispositivo=device,
    )


def _respuesta_intento(record):
    return Response(
        RegistroAccesoSerializer(record).data,
        status=status.HTTP_201_CREATED,
    )


class AccesoUIDView(APIView):
    """Lector RFID simulado: se autentica con X-Device-Id y X-Device-Key."""

    authentication_classes = [DispositivoAuthentication]
    permission_classes = [EsDispositivoAutenticado]

    def post(self, request: Request) -> Response:
        request_serializer = AccesoUIDSerializer(data=request.data)
        request_serializer.is_valid(raise_exception=True)
        device = request.auth
        point = get_object_or_404(
            PuntoAcceso.objects.select_related("terreno", "vivienda"),
            pk=request_serializer.validated_data["acceso"],
        )
        if device.punto_acceso_id != point.pk:
            raise PermissionDenied(
                "El lector no está asignado al acceso solicitado."
            )

        uid = request_serializer.validated_data["uid"]
        credential = (
            CredencialRFID.objects.select_related("titular")
            .filter(uid=uid)
            .first()
        )
        person = None
        denial_reason = None
        if credential is None:
            denial_reason = MOTIVO_UID_DESCONOCIDO
        else:
            person = credential.titular
            if credential.estado != CredencialRFIDEstado.ACTIVA:
                denial_reason = MOTIVO_CREDENCIAL_BLOQUEADA

        record = registrar_intento(
            point=point,
            medio=RegistroAccesoMedio.UID,
            person=person,
            credential=credential,
            received_uid=uid,
            device=device,
            denial_reason=denial_reason,
        )
        return _respuesta_intento(record)


class AccesoMovilView(APIView):
    """Solicitud desde la app: la persona se obtiene del JWT (request.user)."""

    permission_classes = [IsAuthenticated]

    def post(self, request: Request) -> Response:
        request_serializer = AccesoMovilSerializer(data=request.data)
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
        denial_reason = None
        if not request_serializer.validated_data["proximidad_confirmada"]:
            denial_reason = MOTIVO_FUERA_DE_RANGO

        record = registrar_intento(
            point=point,
            medio=RegistroAccesoMedio.MOVIL,
            person=profile.persona,
            denial_reason=denial_reason,
        )
        return _respuesta_intento(record)


def _obtener_invitacion_para_canje(codigo):
    """Bloquea la fila de la invitación hasta el fin de la transacción (MySQL)."""
    return (
        Invitacion.objects.select_for_update()
        .filter(codigo_qr=codigo)
        .first()
    )


def _motivo_rechazo_qr(invitacion, point, now):
    if invitacion is None:
        return MOTIVO_QR_DESCONOCIDO
    if invitacion.acceso_id != point.pk:
        return MOTIVO_QR_OTRO_ACCESO
    if invitacion.estado == InvitacionEstado.REVOCADA:
        return MOTIVO_QR_REVOCADA
    if invitacion.estado == InvitacionEstado.UTILIZADA:
        return MOTIVO_QR_UTILIZADA
    if invitacion.esta_vencida(now):
        return MOTIVO_QR_VENCIDA
    # La autoridad se vuelve a comprobar al canjear: si el solicitante dejó la
    # vivienda o el terreno, su invitación ya no abre la puerta.
    if not puntos_invitables(invitacion.solicitante).filter(pk=point.pk).exists():
        return MOTIVO_QR_SIN_AUTORIDAD
    if not point.activo:
        return MOTIVO_ACCESO_DESHABILITADO
    return None


class AccesoInvitacionView(APIView):
    """Canje público de una invitación QR: no requiere JWT ni cuenta del invitado.

    El código funciona como credencial de un solo uso para un acceso. Un canje
    permitido consume la invitación y guarda el intento en la misma transacción.
    Un rechazo (código desconocido, otra puerta, revocada, utilizada, vencida o
    acceso deshabilitado) también se registra, pero no consume la invitación.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [CanjeQrThrottle]

    def post(self, request: Request) -> Response:
        request_serializer = AccesoInvitacionSerializer(data=request.data)
        request_serializer.is_valid(raise_exception=True)
        point = get_object_or_404(
            PuntoAcceso.objects.select_related("terreno"),
            pk=request_serializer.validated_data["acceso"],
        )
        codigo = request_serializer.validated_data["codigo_qr"]

        with transaction.atomic():
            now = timezone.now()
            invitacion = _obtener_invitacion_para_canje(codigo)
            motivo = _motivo_rechazo_qr(invitacion, point, now)
            if motivo is None:
                # Actualización condicional: aunque dos solicitudes lean la
                # invitación como vigente, solo una logra consumirla.
                consumida = Invitacion.objects.filter(
                    pk=invitacion.pk,
                    estado=InvitacionEstado.VIGENTE,
                    vence_en__gt=now,
                ).update(estado=InvitacionEstado.UTILIZADA, utilizada_en=now)
                if not consumida:
                    motivo = MOTIVO_QR_UTILIZADA

            permitido = motivo is None
            record = RegistroAcceso.objects.create(
                punto_acceso=point,
                fecha_hora=now,
                medio=RegistroAccesoMedio.QR,
                resultado=(
                    RegistroAccesoResultado.PERMITIDO
                    if permitido
                    else RegistroAccesoResultado.DENEGADO
                ),
                motivo=MOTIVO_INVITACION_VIGENTE if permitido else motivo,
                # Se guarda la invitación (invitado y solicitante), nunca el código.
                invitacion=invitacion,
            )

        data = {
            "intento_id": record.pk,
            "resultado": record.resultado,
            "motivo": record.motivo,
        }
        if permitido:
            # Solo datos mínimos del invitado tras un canje válido.
            data["persona"] = {"nombre": invitacion.nombre_invitado, "tipo": "invitado"}
        data["acceso"] = {"id": point.pk, "nombre": point.nombre}
        if permitido:
            data["invitacion_estado"] = InvitacionEstado.UTILIZADA
        return Response(data, status=status.HTTP_201_CREATED)


class RegistroAccesoFilter(BaseFilterBackend):
    """Filtros opcionales del historial. Se aplican sobre el queryset ya limitado por permisos."""

    id_filters = {
        "persona": "persona_id",
        "terreno": "punto_acceso__terreno_id",
        "acceso": "punto_acceso_id",
    }

    def filter_queryset(self, request, queryset, view):
        params = request.query_params
        for parameter, field in self.id_filters.items():
            value = params.get(parameter)
            if value is not None:
                parsed_value = serializers.IntegerField(min_value=1).run_validation(
                    value
                )
                queryset = queryset.filter(**{field: parsed_value})

        for parameter, choices in (
            ("resultado", RegistroAccesoResultado.choices),
            ("medio", RegistroAccesoMedio.choices),
        ):
            value = params.get(parameter)
            if value is not None:
                value = serializers.ChoiceField(choices=choices).run_validation(value)
                queryset = queryset.filter(**{parameter: value})

        for parameter, field in (
            ("desde", "fecha_hora__gte"),
            ("hasta", "fecha_hora__lte"),
        ):
            value = params.get(parameter)
            if value is not None:
                parsed_value = serializers.DateTimeField().run_validation(value)
                queryset = queryset.filter(**{field: parsed_value})
        return queryset


class PersonaViewSet(ScopedModelViewSet):
    queryset = Persona.objects.order_by("id")
    serializer_class = PersonaSerializer
    ordering_fields = ("id", "nombre", "apellido")
    ordering = ("id",)


class CredencialRFIDViewSet(ScopedModelViewSet):
    queryset = CredencialRFID.objects.select_related("titular").order_by("id")
    serializer_class = CredencialRFIDSerializer
    ordering_fields = ("id", "uid", "estado", "titular")
    ordering = ("id",)


class UsuarioViewSet(ProtectedDeleteModelViewSet):
    queryset = Usuario.objects.select_related("cuenta", "persona").order_by("id")
    serializer_class = UsuarioSerializer
    ordering_fields = ("id", "cuenta__username", "persona__nombre", "persona__apellido")
    ordering = ("id",)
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
    ordering_fields = ("id", "nombre", "administrador", "duracion_invitacion_minutos")
    ordering = ("id",)

    @action(detail=True, methods=("post",), url_path="duracion-invitacion")
    def duracion_invitacion(self, request, pk=None):
        """Cambia la duración predeterminada; solo el administrador del terreno.

        Afecta a las invitaciones nuevas; las existentes requieren ajuste explícito.
        """
        body = DuracionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        nuevo = body.validated_data["duracion_minutos"]
        with transaction.atomic():
            visible = get_object_or_404(self.get_queryset(), pk=pk)
            terreno = Terreno.objects.select_for_update().get(pk=visible.pk)
            admin = _administrador_del_terreno(request.user, terreno)
            anterior = terreno.duracion_invitacion_minutos
            if nuevo == anterior:
                raise ValidationError(
                    {"duracion_minutos": "La duración nueva es igual a la actual."}
                )
            terreno.duracion_invitacion_minutos = nuevo
            terreno.save(update_fields=("duracion_invitacion_minutos",))
            cambio = CambioDuracionInvitacion.objects.create(
                alcance=CambioDuracionAlcance.PREDETERMINADO,
                terreno=terreno,
                cambiado_por=admin,
                fecha_hora=timezone.now(),
                valor_anterior=anterior,
                valor_nuevo=nuevo,
            )
        return Response(
            {
                "terreno": TerrenoSerializer(terreno).data,
                "cambio": CambioDuracionInvitacionSerializer(cambio).data,
            }
        )


class ViviendaViewSet(ScopedModelViewSet):
    queryset = Vivienda.objects.order_by("id")
    serializer_class = ViviendaSerializer
    ordering_fields = ("id", "identificador", "tipo", "terreno")
    ordering = ("id",)


class PuntoAccesoViewSet(ScopedModelViewSet):
    queryset = PuntoAcceso.objects.order_by("id")
    serializer_class = PuntoAccesoSerializer
    ordering_fields = ("id", "nombre", "tipo", "terreno", "activo")
    ordering = ("id",)


class RegistroAccesoViewSet(ReadOnlyModelViewSet):
    queryset = RegistroAcceso.objects.select_related(
        "punto_acceso",
        "persona",
        "credencial",
        "dispositivo",
        "invitacion",
    )
    serializer_class = RegistroAccesoSerializer
    permission_classes = [ScopedResourcePermission]
    filter_backends = [RegistroAccesoFilter, StableOrderingFilter]
    ordering_fields = ("id", "fecha_hora", "resultado", "medio", "punto_acceso", "persona")
    ordering = ("-fecha_hora", "-id")

    def get_queryset(self):
        return scoped_queryset(super().get_queryset(), self.request.user)


class PermisoPuntoViewSet(CompositeKeyModelViewSet):
    queryset = PermisoPunto.objects.order_by("vinculo_laboral_id", "punto_acceso_id")
    serializer_class = PermisoPuntoSerializer
    ordering_fields = ("vinculo_laboral", "punto_acceso")
    ordering = ("vinculo_laboral", "punto_acceso")
    ordering_tiebreak = ("vinculo_laboral", "punto_acceso")
    composite_lookup_fields = ("vinculo_laboral_id", "punto_acceso_id")


class VinculoLaboralViewSet(ScopedModelViewSet):
    queryset = VinculoLaboral.objects.order_by("id")
    serializer_class = VinculoLaboralSerializer
    ordering_fields = ("id", "funcion", "persona", "terreno", "activo")
    ordering = ("id",)


class VinculoViviendaViewSet(CompositeKeyModelViewSet):
    queryset = VinculoVivienda.objects.order_by("persona_id", "vivienda_id")
    serializer_class = VinculoViviendaSerializer
    ordering_fields = ("persona", "vivienda", "rol")
    ordering = ("persona", "vivienda")
    ordering_tiebreak = ("persona", "vivienda")
    composite_lookup_fields = ("persona_id", "vivienda_id")


class DispositivoAccesoViewSet(ProtectedDeleteModelViewSet):
    queryset = DispositivoAcceso.objects.select_related(
        "punto_acceso"
    ).order_by("id")
    serializer_class = DispositivoAccesoSerializer
    ordering_fields = ("id", "nombre", "punto_acceso", "activo")
    ordering = ("id",)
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


def _administrador_del_terreno(user, terreno):
    """Persona del usuario si administra el terreno; si no, 403."""
    persona = persona_de(user)
    if persona is None or terreno.administrador_id != persona.pk:
        raise PermissionDenied(
            "Solo el administrador del terreno puede modificar la duración."
        )
    return persona


MOTIVOS_NO_MODIFICABLE = {
    InvitacionEstado.UTILIZADA: "La invitación ya fue utilizada.",
    InvitacionEstado.REVOCADA: "La invitación ya fue revocada.",
}


def _exigir_vigente(invitacion, now):
    """No se reactivan ni modifican invitaciones utilizadas, revocadas o vencidas."""
    if invitacion.estado in MOTIVOS_NO_MODIFICABLE:
        raise ValidationError({"estado": MOTIVOS_NO_MODIFICABLE[invitacion.estado]})
    if invitacion.esta_vencida(now):
        raise ValidationError({"estado": "La invitación ya está vencida."})


def generar_qr_png(codigo):
    buffer = BytesIO()
    segno.make(codigo, error="m", micro=False).save(buffer, kind="png", scale=10, border=4)
    return buffer.getvalue()


class InvitacionViewSet(
    mixins.CreateModelMixin,
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    GenericViewSet,
):
    """Invitaciones temporales con QR.

    POST crea la invitación (requiere JWT y autoridad sobre el acceso).
    GET lista/detalle solo muestra las del solicitante o del terreno que administra.
    """

    queryset = Invitacion.objects.select_related("acceso", "solicitante").order_by(
        "-emitida_en", "-id"
    )
    serializer_class = InvitacionSerializer
    permission_classes = [IsAuthenticated]
    ordering_fields = ("id", "emitida_en", "vence_en", "estado", "nombre_invitado", "acceso")
    ordering = ("-emitida_en",)
    ordering_tiebreak = ("-id",)

    def get_queryset(self):
        return scoped_queryset(super().get_queryset(), self.request.user)

    def perform_create(self, serializer):
        solicitante = persona_de(self.request.user)
        if solicitante is None:
            raise PermissionDenied("Tu cuenta no está asociada a una persona.")
        acceso = serializer.validated_data["acceso"]
        if not puntos_invitables(solicitante).filter(pk=acceso.pk).exists():
            raise PermissionDenied("No tienes autoridad para invitar a este acceso.")
        if not acceso.activo:
            raise ValidationError({"acceso": "El acceso está inactivo."})

        # El servidor fija la duración vigente del terreno y calcula el vencimiento.
        emitida_en = timezone.now()
        duracion = acceso.terreno.duracion_invitacion_minutos
        serializer.save(
            solicitante=solicitante,
            emitida_en=emitida_en,
            duracion_minutos=duracion,
            vence_en=Invitacion.calcular_vencimiento(emitida_en, duracion),
            estado=InvitacionEstado.VIGENTE,
            codigo_qr=token_urlsafe(32),
        )

    @action(detail=True, methods=("get",), url_path="qr")
    def qr(self, request, pk=None):
        """Imagen PNG del QR; codifica exactamente el valor de codigo_qr.

        Usa el mismo queryset con permisos: solo el solicitante y el
        administrador del terreno la obtienen; otro usuario recibe 404.
        La imagen no cambia al ajustar la duración: el servidor consulta el
        vencimiento actualizado al canjear.
        """
        invitacion = self.get_object()
        return HttpResponse(
            generar_qr_png(invitacion.codigo_qr),
            content_type="image/png",
            headers={
                "Content-Disposition": f'inline; filename="invitacion-{invitacion.pk}.png"',
                # El código funciona como credencial: no guardarlo en cachés.
                "Cache-Control": "no-store",
            },
        )

    def _invitacion_bloqueada(self, pk):
        # Primero el queryset con permisos (otro usuario recibe 404); luego se
        # bloquea la fila sin DISTINCT, compatible con MySQL.
        visible = get_object_or_404(self.get_queryset(), pk=pk)
        return (
            Invitacion.objects.select_for_update()
            .select_related("acceso__terreno")
            .get(pk=visible.pk)
        )

    @action(detail=True, methods=("post",))
    def revocar(self, request, pk=None):
        """Revoca una invitación vigente: el solicitante o el administrador del terreno."""
        with transaction.atomic():
            invitacion = self._invitacion_bloqueada(pk)
            persona = persona_de(request.user)
            if persona is None or persona.pk not in (
                invitacion.solicitante_id,
                invitacion.acceso.terreno.administrador_id,
            ):
                raise PermissionDenied(
                    "Solo el solicitante o el administrador del terreno pueden revocarla."
                )
            now = timezone.now()
            _exigir_vigente(invitacion, now)
            invitacion.estado = InvitacionEstado.REVOCADA
            invitacion.revocada_en = now
            invitacion.revocada_por = persona
            invitacion.save(update_fields=("estado", "revocada_en", "revocada_por"))
        return Response(self.get_serializer(invitacion).data)

    @action(detail=True, methods=("post",), url_path="ajustar-duracion")
    def ajustar_duracion(self, request, pk=None):
        """Ajusta la duración de una invitación vigente; solo el administrador del terreno.

        Conserva emitida_en y recalcula vence_en; el QR no cambia porque el
        servidor consulta el vencimiento actualizado al canjear.
        """
        body = DuracionSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        nuevo = body.validated_data["duracion_minutos"]
        with transaction.atomic():
            invitacion = self._invitacion_bloqueada(pk)
            terreno = invitacion.acceso.terreno
            admin = _administrador_del_terreno(request.user, terreno)
            now = timezone.now()
            _exigir_vigente(invitacion, now)
            anterior = invitacion.duracion_minutos
            if nuevo == anterior:
                raise ValidationError(
                    {"duracion_minutos": "La duración nueva es igual a la actual."}
                )
            invitacion.duracion_minutos = nuevo
            invitacion.vence_en = Invitacion.calcular_vencimiento(invitacion.emitida_en, nuevo)
            invitacion.save(update_fields=("duracion_minutos", "vence_en"))
            CambioDuracionInvitacion.objects.create(
                alcance=CambioDuracionAlcance.INVITACION,
                terreno=terreno,
                invitacion=invitacion,
                cambiado_por=admin,
                fecha_hora=now,
                valor_anterior=anterior,
                valor_nuevo=nuevo,
            )
        return Response(self.get_serializer(invitacion).data)


class CambioDuracionInvitacionViewSet(ReadOnlyModelViewSet):
    """Auditoría de cambios de duración: solo lectura, para el administrador del terreno."""

    queryset = CambioDuracionInvitacion.objects.select_related(
        "terreno", "invitacion", "cambiado_por"
    )
    serializer_class = CambioDuracionInvitacionSerializer
    permission_classes = [IsAuthenticated]
    ordering_fields = ("id", "fecha_hora", "alcance", "terreno")
    ordering = ("-fecha_hora",)
    ordering_tiebreak = ("-id",)

    def get_queryset(self):
        return scoped_queryset(super().get_queryset(), self.request.user)


class InfoView(APIView):
    """GET /api/info/: información pública del proyecto, sin JWT ni paginación."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        return Response(settings.PROJECT_INFO)
