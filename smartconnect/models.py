from django.conf import settings
from django.core.exceptions import ValidationError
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


class RegistroAccesoCanal(models.TextChoices):
    RFID = "rfid", "RFID"
    APP = "app", "Aplicación"


class Persona(models.Model):
    nombre = models.CharField(max_length=100)
    apellido = models.CharField(max_length=100)

    def __str__(self):
        return f"{self.nombre} {self.apellido}"


class Terreno(models.Model):
    nombre = models.CharField(max_length=100)
    administrador = models.ForeignKey(
        Persona,
        on_delete=models.PROTECT,
        related_name="terrenos_administrados",
    )

    def __str__(self):
        return self.nombre


class Vivienda(DomainValidatedModel):
    terreno = models.ForeignKey(
        Terreno,
        on_delete=models.PROTECT,
        related_name="viviendas",
    )
    identificador = models.CharField(max_length=100)
    tipo = models.CharField(max_length=100)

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
    activo = models.BooleanField(default=True)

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
    nombre = models.CharField(max_length=100)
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
    uid = models.CharField(max_length=100, unique=True)
    estado = models.CharField(max_length=100)

    def __str__(self):
        return self.uid


class DispositivoAcceso(models.Model):
    punto_acceso = models.ForeignKey(
        "PuntoAcceso",
        on_delete=models.PROTECT,
        related_name="dispositivos",
    )
    nombre = models.CharField(max_length=100)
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


class Visita(models.Model):
    visitante = models.ForeignKey(
        Persona,
        on_delete=models.PROTECT,
        related_name="visitas",
    )
    vivienda_destino = models.ForeignKey(
        Vivienda,
        on_delete=models.PROTECT,
        related_name="visitas",
    )
    registrada_por = models.ForeignKey(
        Usuario,
        on_delete=models.PROTECT,
        related_name="visitas_registradas",
    )
    fecha_hora_registro = models.DateTimeField()
    fecha_hora_salida = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"Visita de {self.visitante} a {self.vivienda_destino}"


class RegistroAcceso(DomainValidatedModel):
    Resultado = RegistroAccesoResultado

    punto_acceso = models.ForeignKey(
        PuntoAcceso,
        on_delete=models.PROTECT,
        related_name="registros_acceso",
    )
    fecha_hora = models.DateTimeField()
    canal = models.CharField(
        max_length=100,
        choices=RegistroAccesoCanal.choices,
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
    visita = models.ForeignKey(
        Visita,
        on_delete=models.SET_NULL,
        related_name="registros_acceso",
        null=True,
        blank=True,
    )
    autorizado_por = models.ForeignKey(
        Usuario,
        on_delete=models.SET_NULL,
        related_name="registros_acceso_autorizados",
        null=True,
        blank=True,
    )
    motivo_denegacion = models.CharField(max_length=100, null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(resultado__in=RegistroAccesoResultado.values),
                name="registro_acceso_resultado_valido",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(resultado=RegistroAccesoResultado.DENEGADO)
                    | (
                        models.Q(motivo_denegacion__isnull=False)
                        & ~models.Q(motivo_denegacion="")
                    )
                ),
                name="registro_denegado_requiere_motivo",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}

        if (
            self.resultado == RegistroAccesoResultado.DENEGADO
            and not (self.motivo_denegacion or "").strip()
        ):
            errors["motivo_denegacion"] = (
                "Indica el motivo cuando el acceso es denegado."
            )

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
            if self.canal != RegistroAccesoCanal.RFID:
                errors["dispositivo"] = (
                    "Solo una solicitud RFID puede asociarse a un lector."
                )
            elif self.dispositivo.punto_acceso_id != self.punto_acceso_id:
                errors["dispositivo"] = (
                    "El lector debe estar asociado al punto del registro."
                )

        if self.visita_id:
            if (
                self.persona_id
                and self.visita.visitante_id != self.persona_id
            ):
                errors["persona"] = (
                    "La persona debe coincidir con el visitante de la visita."
                )
            if (
                self.punto_acceso_id
                and self.visita.vivienda_destino.terreno_id
                != self.punto_acceso.terreno_id
            ):
                errors["visita"] = (
                    "La vivienda de destino y el punto de acceso deben "
                    "pertenecer al mismo terreno."
                )

        if errors:
            raise ValidationError(errors)

    def __str__(self):
        return f"{self.punto_acceso} - {self.fecha_hora} ({self.resultado})"