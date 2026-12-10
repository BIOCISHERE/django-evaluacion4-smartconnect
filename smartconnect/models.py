from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import (
    MaxValueValidator,
    MinLengthValidator,
    MinValueValidator,
)
from django.db import models


class DomainValidatedModel(models.Model):
    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        self.full_clean(validate_unique=False)
        return super().save(*args, **kwargs)


class VinculoViviendaRol(models.TextChoices):
    PROPIETARIO_ADMINISTRADOR = (
        "propietario_administrador",
        "Propietario administrador",
    )
    PROPIETARIO = "propietario", "Propietario"
    ARRENDATARIO = "arrendatario", "Arrendatario"
    CONVIVIENTE = "conviviente", "Conviviente"


class RegistroAccesoResultado(models.TextChoices):
    PERMITIDO = "permitido", "Permitido"
    DENEGADO = "denegado", "Denegado"


class RegistroAccesoMedio(models.TextChoices):
    UID = "uid", "Credencial UID"
    MOVIL = "movil", "Móvil"
    QR = "qr", "Invitación QR"


class VinculoLaboralPerfil(models.TextChoices):
    TRABAJADOR = "trabajador", "Trabajador"
    OPERADOR = "operador", "Operador"


class InvitacionEstado(models.TextChoices):
    VIGENTE = "vigente", "Vigente"
    UTILIZADA = "utilizada", "Utilizada"
    REVOCADA = "revocada", "Revocada"


class CambioDuracionAlcance(models.TextChoices):
    PREDETERMINADO = "predeterminado", "Duración predeterminada del terreno"
    INVITACION = "invitacion", "Invitación vigente"


# Límites documentados para la duración de las invitaciones, en minutos.
DURACION_INVITACION_PREDETERMINADA = 30
DURACION_INVITACION_MINIMA = 1
DURACION_INVITACION_MAXIMA = 1440
VALIDADORES_DURACION = [
    MinValueValidator(
        DURACION_INVITACION_MINIMA,
        f"La duración debe ser de al menos {DURACION_INVITACION_MINIMA} minuto.",
    ),
    MaxValueValidator(
        DURACION_INVITACION_MAXIMA,
        f"La duración no puede superar {DURACION_INVITACION_MAXIMA} minutos.",
    ),
]


class CredencialRFIDEstado(models.TextChoices):
    ACTIVA = "activa", "Activa"
    BLOQUEADA = "bloqueada", "Bloqueada"


class ViviendaTipo(models.TextChoices):
    CASA = "casa", "Casa"
    DEPARTAMENTO = "departamento", "Departamento"


NOMBRE_MINIMO = MinLengthValidator(
    3,
    "Debe tener al menos 3 caracteres.",
)


class Persona(models.Model):
    nombre = models.CharField(max_length=100, validators=[NOMBRE_MINIMO])
    apellido = models.CharField(max_length=100, validators=[NOMBRE_MINIMO])

    def __str__(self):
        return f"{self.nombre} {self.apellido}"


class Terreno(models.Model):
    nombre = models.CharField(max_length=100, validators=[NOMBRE_MINIMO])
    administrador = models.ForeignKey(
        Persona,
        on_delete=models.PROTECT,
        related_name="terrenos_administrados",
    )
    # Solo el administrador del terreno la modifica; afecta a las invitaciones nuevas.
    duracion_invitacion_minutos = models.PositiveIntegerField(
        default=DURACION_INVITACION_PREDETERMINADA,
        validators=VALIDADORES_DURACION,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    duracion_invitacion_minutos__gte=DURACION_INVITACION_MINIMA,
                    duracion_invitacion_minutos__lte=DURACION_INVITACION_MAXIMA,
                ),
                name="terreno_duracion_invitacion_valida",
            )
        ]

    def __str__(self):
        return self.nombre


class Vivienda(DomainValidatedModel):
    terreno = models.ForeignKey(
        Terreno,
        on_delete=models.PROTECT,
        related_name="viviendas",
    )
    identificador = models.CharField(max_length=100)
    tipo = models.CharField(max_length=20, choices=ViviendaTipo.choices)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(tipo__in=ViviendaTipo.values),
                name="vivienda_tipo_valido",
            )
        ]

    def clean(self):
        super().clean()
        if (
            self.pk
            and self.terreno_id
            and self.puntos_acceso.exclude(terreno_id=self.terreno_id).exists()
        ):
            raise ValidationError(
                {
                    "terreno": (
                        "No se puede cambiar el terreno mientras la vivienda "
                        "tenga puntos de acceso asociados a otro terreno."
                    )
                }
            )

    def __str__(self):
        return self.identificador


class VinculoVivienda(DomainValidatedModel):
    Rol = VinculoViviendaRol
    pk = models.CompositePrimaryKey("persona", "vivienda")
    persona = models.ForeignKey(
        Persona,
        on_delete=models.PROTECT,
        related_name="vinculos_vivienda",
    )
    vivienda = models.ForeignKey(
        Vivienda,
        on_delete=models.PROTECT,
        related_name="vinculos_personas",
    )
    rol = models.CharField(max_length=100, choices=VinculoViviendaRol.choices)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(rol__in=VinculoViviendaRol.values),
                name="vinculo_vivienda_rol_valido",
            )
        ]

    def __str__(self):
        return f"{self.persona} - {self.vivienda} ({self.rol})"


class VinculoLaboral(models.Model):
    persona = models.ForeignKey(
        Persona,
        on_delete=models.PROTECT,
        related_name="vinculos_laborales",
    )
    terreno = models.ForeignKey(
        Terreno,
        on_delete=models.PROTECT,
        related_name="vinculos_laborales",
    )
    funcion = models.CharField(max_length=100)
    # El operador puede consultar los maestros de su terreno; el acceso físico
    # sigue dependiendo de sus permisos por punto.
    perfil = models.CharField(
        max_length=20,
        choices=VinculoLaboralPerfil.choices,
        default=VinculoLaboralPerfil.TRABAJADOR,
    )
    activo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(perfil__in=VinculoLaboralPerfil.values),
                name="vinculo_laboral_perfil_valido",
            )
        ]

    def __str__(self):
        return f"{self.persona} - {self.funcion} ({self.terreno})"


class PermisoPunto(DomainValidatedModel):
    pk = models.CompositePrimaryKey("vinculo_laboral", "punto_acceso")
    vinculo_laboral = models.ForeignKey(
        VinculoLaboral,
        on_delete=models.PROTECT,
        related_name="permisos_punto",
    )
    punto_acceso = models.ForeignKey(
        "PuntoAcceso",
        on_delete=models.PROTECT,
        related_name="permisos_vinculos_laborales",
    )

    def clean(self):
        super().clean()
        if not self.vinculo_laboral_id or not self.punto_acceso_id:
            return

        errors = {}
        if not self.vinculo_laboral.activo:
            errors["vinculo_laboral"] = (
                "Solo los vínculos laborales activos pueden recibir permisos."
            )
        if self.vinculo_laboral.terreno_id != self.punto_acceso.terreno_id:
            errors["punto_acceso"] = (
                "El punto de acceso debe pertenecer al terreno del vínculo laboral."
            )
        if errors:
            raise ValidationError(errors)


class PuntoAcceso(DomainValidatedModel):
    terreno = models.ForeignKey(
        Terreno,
        on_delete=models.PROTECT,
        related_name="puntos_acceso",
    )
    vivienda = models.ForeignKey(
        Vivienda,
        on_delete=models.SET_NULL,
        related_name="puntos_acceso",
        null=True,
        blank=True,
    )
    nombre = models.CharField(max_length=100, validators=[NOMBRE_MINIMO])
    tipo = models.CharField(max_length=100)
    uso = models.CharField(max_length=100)
    activo = models.BooleanField(default=True)

    def clean(self):
        super().clean()
        if (
            self.terreno_id
            and self.vivienda_id
            and self.terreno_id != self.vivienda.terreno_id
        ):
            raise ValidationError(
                {"vivienda": "La vivienda debe pertenecer al mismo terreno."}
            )

    def __str__(self):
        return self.nombre


class Usuario(models.Model):
    cuenta = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="smartconnect_profile",
    )
    persona = models.OneToOneField(
        Persona,
        on_delete=models.PROTECT,
        related_name="usuario",
    )

    def __str__(self):
        return f"{self.cuenta.get_username()} - {self.persona}"


class CredencialRFID(models.Model):
    titular = models.ForeignKey(
        Persona,
        on_delete=models.PROTECT,
        related_name="credenciales_rfid",
    )
    Estado = CredencialRFIDEstado

    uid = models.CharField(max_length=100, unique=True)
    estado = models.CharField(
        max_length=20,
        choices=CredencialRFIDEstado.choices,
        default=CredencialRFIDEstado.ACTIVA,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(estado__in=CredencialRFIDEstado.values),
                name="credencial_rfid_estado_valido",
            )
        ]

    def __str__(self):
        return self.uid


class DispositivoAcceso(models.Model):
    punto_acceso = models.ForeignKey(
        "PuntoAcceso",
        on_delete=models.PROTECT,
        related_name="dispositivos",
    )
    nombre = models.CharField(max_length=100, validators=[NOMBRE_MINIMO])
    clave_hash = models.CharField(max_length=128)
    activo = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("punto_acceso", "nombre"),
                name="dispositivo_punto_nombre_uniq",
            )
        ]

    def __str__(self):
        return f"{self.nombre} - {self.punto_acceso}"


class Invitacion(DomainValidatedModel):
    """Invitación temporal de un solicitante para un invitado sin cuenta.

    El código QR funciona como credencial de un solo uso para un acceso.
    "Vencida" no se guarda como estado: se calcula comparando vence_en con la
    hora actual, así un ajuste de duración cambia el vencimiento del mismo QR.
    """

    Estado = InvitacionEstado

    solicitante = models.ForeignKey(
        Persona,
        on_delete=models.PROTECT,
        related_name="invitaciones_solicitadas",
    )
    nombre_invitado = models.CharField(max_length=100, validators=[NOMBRE_MINIMO])
    acceso = models.ForeignKey(
        PuntoAcceso,
        on_delete=models.PROTECT,
        related_name="invitaciones",
    )
    codigo_qr = models.CharField(max_length=64, unique=True, editable=False)
    emitida_en = models.DateTimeField()
    duracion_minutos = models.PositiveIntegerField(validators=VALIDADORES_DURACION)
    vence_en = models.DateTimeField()
    estado = models.CharField(
        max_length=20,
        choices=InvitacionEstado.choices,
        default=InvitacionEstado.VIGENTE,
    )
    utilizada_en = models.DateTimeField(null=True, blank=True)
    revocada_en = models.DateTimeField(null=True, blank=True)
    revocada_por = models.ForeignKey(
        Persona,
        on_delete=models.PROTECT,
        related_name="invitaciones_revocadas",
        null=True,
        blank=True,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(estado__in=InvitacionEstado.values),
                name="invitacion_estado_valido",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    duracion_minutos__gte=DURACION_INVITACION_MINIMA,
                    duracion_minutos__lte=DURACION_INVITACION_MAXIMA,
                ),
                name="invitacion_duracion_valida",
            ),
            models.CheckConstraint(
                condition=models.Q(vence_en__gt=models.F("emitida_en")),
                name="invitacion_vence_despues_de_emitir",
            ),
        ]

    @staticmethod
    def calcular_vencimiento(emitida_en, duracion_minutos):
        return emitida_en + timedelta(minutes=duracion_minutos)

    def esta_vencida(self, ahora):
        return ahora >= self.vence_en

    def esta_vigente(self, ahora):
        return self.estado == InvitacionEstado.VIGENTE and not self.esta_vencida(ahora)

    def clean(self):
        super().clean()
        errors = {}
        if self.emitida_en and self.duracion_minutos:
            esperado = self.calcular_vencimiento(self.emitida_en, self.duracion_minutos)
            if self.vence_en != esperado:
                errors["vence_en"] = (
                    "El vencimiento debe ser la emisión más la duración aplicada."
                )
        if self.estado == InvitacionEstado.UTILIZADA and not self.utilizada_en:
            errors["utilizada_en"] = "Indica cuándo se utilizó la invitación."
        if self.estado == InvitacionEstado.REVOCADA and not (
            self.revocada_en and self.revocada_por_id
        ):
            errors["revocada_en"] = "Indica cuándo y quién revocó la invitación."
        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"Invitación de {self.solicitante} para {self.nombre_invitado}"


class CambioDuracionInvitacion(DomainValidatedModel):
    """Auditoría de los cambios de duración: quién, cuándo y valores anterior y nuevo."""

    Alcance = CambioDuracionAlcance

    alcance = models.CharField(max_length=20, choices=CambioDuracionAlcance.choices)
    terreno = models.ForeignKey(
        Terreno,
        on_delete=models.PROTECT,
        related_name="cambios_duracion",
    )
    invitacion = models.ForeignKey(
        Invitacion,
        on_delete=models.PROTECT,
        related_name="cambios_duracion",
        null=True,
        blank=True,
    )
    cambiado_por = models.ForeignKey(
        Persona,
        on_delete=models.PROTECT,
        related_name="cambios_duracion_realizados",
    )
    fecha_hora = models.DateTimeField()
    valor_anterior = models.PositiveIntegerField(validators=VALIDADORES_DURACION)
    valor_nuevo = models.PositiveIntegerField(validators=VALIDADORES_DURACION)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        alcance=CambioDuracionAlcance.PREDETERMINADO,
                        invitacion__isnull=True,
                    )
                    | models.Q(
                        alcance=CambioDuracionAlcance.INVITACION,
                        invitacion__isnull=False,
                    )
                ),
                name="cambio_duracion_alcance_coherente",
            )
        ]

    def clean(self):
        super().clean()
        if (
            self.invitacion_id
            and self.terreno_id
            and self.invitacion.acceso.terreno_id != self.terreno_id
        ):
            raise ValidationError(
                {"invitacion": "La invitación debe pertenecer al terreno indicado."}
            )

    def __str__(self):
        return (
            f"{self.get_alcance_display()}: {self.valor_anterior} -> "
            f"{self.valor_nuevo} min"
        )


class RegistroAcceso(DomainValidatedModel):
    Resultado = RegistroAccesoResultado
    Medio = RegistroAccesoMedio

    punto_acceso = models.ForeignKey(
        PuntoAcceso,
        on_delete=models.PROTECT,
        related_name="registros_acceso",
    )
    fecha_hora = models.DateTimeField()
    medio = models.CharField(
        max_length=10,
        choices=RegistroAccesoMedio.choices,
    )
    resultado = models.CharField(
        max_length=100,
        choices=RegistroAccesoResultado.choices,
    )
    persona = models.ForeignKey(
        Persona,
        on_delete=models.SET_NULL,
        related_name="registros_acceso",
        null=True,
        blank=True,
    )
    credencial = models.ForeignKey(
        CredencialRFID,
        on_delete=models.SET_NULL,
        related_name="registros_acceso",
        null=True,
        blank=True,
    )
    uid_recibido = models.CharField(max_length=100, null=True, blank=True)
    dispositivo = models.ForeignKey(
        DispositivoAcceso,
        on_delete=models.PROTECT,
        related_name="registros_acceso",
        null=True,
        blank=True,
    )
    # Para QR se guarda la invitación (que identifica al invitado y al
    # solicitante), nunca el código completo.
    invitacion = models.ForeignKey(
        Invitacion,
        on_delete=models.PROTECT,
        related_name="registros_acceso",
        null=True,
        blank=True,
    )
    motivo = models.CharField(max_length=150)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(resultado__in=RegistroAccesoResultado.values),
                name="registro_acceso_resultado_valido",
            ),
            models.CheckConstraint(
                condition=models.Q(medio__in=RegistroAccesoMedio.values),
                name="registro_acceso_medio_valido",
            ),
            models.CheckConstraint(
                condition=~models.Q(motivo=""),
                name="registro_acceso_requiere_motivo",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}

        if not (self.motivo or "").strip():
            errors["motivo"] = "Indica el motivo del resultado."

        if self.credencial_id:
            if not self.persona_id:
                errors["persona"] = (
                    "Una credencial reconocida debe asociarse a su titular."
                )
            elif self.credencial.titular_id != self.persona_id:
                errors["persona"] = (
                    "La persona debe ser el titular de la credencial."
                )
            if (
                self.uid_recibido
                and self.uid_recibido != self.credencial.uid
            ):
                errors["uid_recibido"] = (
                    "El UID recibido debe coincidir con la credencial reconocida."
                )

        if self.dispositivo_id:
            if self.medio != RegistroAccesoMedio.UID:
                errors["dispositivo"] = (
                    "Solo un intento por UID puede asociarse a un lector."
                )
            elif self.dispositivo.punto_acceso_id != self.punto_acceso_id:
                errors["dispositivo"] = (
                    "El lector debe estar asociado al punto del registro."
                )

        if self.medio == RegistroAccesoMedio.QR:
            if self.persona_id or self.credencial_id or self.dispositivo_id:
                errors["medio"] = (
                    "Un intento QR no identifica persona, credencial ni lector: "
                    "se registra la invitación."
                )
            if self.uid_recibido:
                errors["uid_recibido"] = "Un intento QR no guarda UID."
        elif self.invitacion_id:
            errors["invitacion"] = "Solo un intento QR puede asociarse a una invitación."

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.punto_acceso} - {self.fecha_hora} ({self.resultado})"