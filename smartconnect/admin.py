from django.contrib import admin

# VinculoVivienda y PermisoPunto usan clave primaria compuesta y Django Admin
# no las admite; se administran por la API.
from .models import (
    CambioDuracionInvitacion,
    CredencialRFID,
    DispositivoAcceso,
    Invitacion,
    Persona,
    PuntoAcceso,
    RegistroAcceso,
    Terreno,
    Usuario,
    VinculoLaboral,
    Vivienda,
)


@admin.register(Persona)
class PersonaAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "apellido")
    search_fields = ("nombre", "apellido")


@admin.register(Usuario)
class UsuarioAdmin(admin.ModelAdmin):
    list_display = ("cuenta", "persona")
    search_fields = ("cuenta__username", "persona__nombre", "persona__apellido")


@admin.register(Terreno)
class TerrenoAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "administrador", "duracion_invitacion_minutos")
    search_fields = ("nombre",)


@admin.register(Vivienda)
class ViviendaAdmin(admin.ModelAdmin):
    list_display = ("id", "identificador", "tipo", "terreno")
    list_filter = ("tipo",)


@admin.register(PuntoAcceso)
class PuntoAccesoAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "tipo", "uso", "terreno", "vivienda", "activo")
    list_filter = ("activo",)


@admin.register(VinculoLaboral)
class VinculoLaboralAdmin(admin.ModelAdmin):
    list_display = ("id", "persona", "terreno", "funcion", "perfil", "activo")
    list_filter = ("perfil", "activo")


@admin.register(CredencialRFID)
class CredencialRFIDAdmin(admin.ModelAdmin):
    list_display = ("id", "uid", "titular", "estado")
    list_filter = ("estado",)
    search_fields = ("uid",)


@admin.register(DispositivoAcceso)
class DispositivoAccesoAdmin(admin.ModelAdmin):
    list_display = ("id", "nombre", "punto_acceso", "activo")
    exclude = ("clave_hash",)


@admin.register(Invitacion)
class InvitacionAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "nombre_invitado",
        "solicitante",
        "acceso",
        "estado",
        "emitida_en",
        "vence_en",
    )
    list_filter = ("estado",)
    exclude = ("codigo_qr",)
    readonly_fields = ("utilizada_en", "revocada_en", "revocada_por")


@admin.register(CambioDuracionInvitacion)
class CambioDuracionInvitacionAdmin(admin.ModelAdmin):
    list_display = (
        "alcance",
        "terreno",
        "invitacion",
        "cambiado_por",
        "fecha_hora",
        "valor_anterior",
        "valor_nuevo",
    )

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(RegistroAcceso)
class RegistroAccesoAdmin(admin.ModelAdmin):
    list_display = ("id", "fecha_hora", "medio", "resultado", "punto_acceso", "persona")
    list_filter = ("medio", "resultado")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
