from django.db.models import Q
from rest_framework.permissions import BasePermission, SAFE_METHODS

from .models import (
    CambioDuracionInvitacion,
    CredencialRFID,
    DispositivoAcceso,
    Invitacion,
    Persona,
    PermisoPunto,
    PuntoAcceso,
    RegistroAcceso,
    Terreno,
    Usuario,
    VinculoLaboral,
    VinculoLaboralPerfil,
    VinculoVivienda,
    VinculoViviendaRol,
    Vivienda,
)


def _profile(user):
    if not user.is_authenticated:
        return None
    return Usuario.objects.select_related("persona").filter(cuenta=user).first()


def scoped_queryset(queryset, user):
    if user.is_staff:
        return queryset

    profile = _profile(user)
    if profile is None:
        return queryset.none()

    person = profile.persona
    managed_terrains = Terreno.objects.filter(
        administrador_id=person.pk
    ).values("pk")
    own_homes = VinculoVivienda.objects.filter(
        persona_id=person.pk
    ).values("vivienda_id")
    managed_homes = VinculoVivienda.objects.filter(
        persona_id=person.pk,
        rol=VinculoViviendaRol.PROPIETARIO_ADMINISTRADOR,
    ).values("vivienda_id")
    own_work_links = VinculoLaboral.objects.filter(
        persona_id=person.pk,
        activo=True,
    ).values("pk")
    own_work_terrains = VinculoLaboral.objects.filter(
        persona_id=person.pk,
        activo=True,
    ).values("terreno_id")
    # Perfil Operador: consulta (solo lectura) los maestros de los terrenos
    # donde tiene un vínculo laboral activo con ese perfil.
    operator_terrains = VinculoLaboral.objects.filter(
        persona_id=person.pk,
        activo=True,
        perfil=VinculoLaboralPerfil.OPERADOR,
    ).values("terreno_id")
    resident_terrains = Vivienda.objects.filter(
        pk__in=own_homes
    ).values("terreno_id")
    active_work_points = PermisoPunto.objects.filter(
        vinculo_laboral_id__in=own_work_links,
        vinculo_laboral__activo=True,
    ).values("punto_acceso_id")
    allowed_points = PuntoAcceso.objects.filter(
        Q(terreno_id__in=managed_terrains)
        | Q(terreno_id__in=resident_terrains, vivienda__isnull=True)
        | Q(vivienda_id__in=own_homes)
        | Q(pk__in=active_work_points)
        | Q(terreno_id__in=operator_terrains)
    ).values("pk")

    model = queryset.model
    if model is Persona:
        return queryset.filter(
            Q(pk=person.pk)
            | Q(vinculos_vivienda__vivienda_id__in=managed_homes)
            | Q(vinculos_vivienda__vivienda__terreno_id__in=managed_terrains)
            | Q(vinculos_laborales__terreno_id__in=managed_terrains)
            | Q(vinculos_vivienda__vivienda__terreno_id__in=operator_terrains)
            | Q(vinculos_laborales__terreno_id__in=operator_terrains)
            | Q(terrenos_administrados__in=operator_terrains)
        ).distinct()
    if model is Terreno:
        return queryset.filter(
            Q(administrador_id=person.pk)
            | Q(pk__in=resident_terrains)
            | Q(pk__in=own_work_terrains)
        ).distinct()
    if model is Vivienda:
        return queryset.filter(
            Q(pk__in=own_homes)
            | Q(pk__in=managed_homes)
            | Q(terreno_id__in=managed_terrains)
            | Q(terreno_id__in=operator_terrains)
        ).distinct()
    if model is PuntoAcceso:
        return queryset.filter(pk__in=allowed_points)
    if model is VinculoVivienda:
        return queryset.filter(
            Q(persona_id=person.pk)
            | Q(vivienda_id__in=managed_homes)
            | Q(vivienda__terreno_id__in=managed_terrains)
        ).distinct()
    if model is VinculoLaboral:
        return queryset.filter(
            Q(persona_id=person.pk) | Q(terreno_id__in=managed_terrains)
        ).distinct()
    if model is PermisoPunto:
        return queryset.filter(
            Q(vinculo_laboral__persona_id=person.pk)
            | Q(punto_acceso__terreno_id__in=managed_terrains)
        ).distinct()
    if model is CredencialRFID:
        return queryset.filter(
            Q(titular_id=person.pk)
            | Q(titular__vinculos_vivienda__vivienda_id__in=managed_homes)
            | Q(titular__vinculos_vivienda__vivienda__terreno_id__in=managed_terrains)
            | Q(titular__vinculos_laborales__terreno_id__in=managed_terrains)
        ).distinct()
    if model is RegistroAcceso:
        return queryset.filter(
            Q(persona_id=person.pk)
            | Q(punto_acceso__terreno_id__in=managed_terrains)
        ).distinct()
    if model is CambioDuracionInvitacion:
        return queryset.filter(terreno_id__in=managed_terrains)
    if model is Invitacion:
        # El código QR solo lo ven el solicitante y el administrador del terreno.
        return queryset.filter(
            Q(solicitante_id=person.pk) | Q(acceso__terreno_id__in=managed_terrains)
        ).distinct()
    if model in (Usuario, DispositivoAcceso):
        return queryset.none()
    return queryset.none()


def persona_de(user):
    """Persona asociada a la cuenta autenticada, o None si no tiene perfil."""
    profile = _profile(user)
    return profile.persona if profile else None


def puntos_invitables(person):
    """Accesos para los que la persona tiene autoridad de invitar.

    - Administrador del terreno: cualquier acceso de su terreno.
    - Propietario administrador de una vivienda: la puerta privada de esa
      vivienda y los accesos comunes (sin vivienda) de su terreno.
    Propietarios normales, arrendatarios, convivientes y trabajadores no
    generan invitaciones.
    """
    managed_terrains = Terreno.objects.filter(administrador_id=person.pk).values("pk")
    managed_homes = VinculoVivienda.objects.filter(
        persona_id=person.pk,
        rol=VinculoViviendaRol.PROPIETARIO_ADMINISTRADOR,
    ).values("vivienda_id")
    managed_home_terrains = Vivienda.objects.filter(pk__in=managed_homes).values(
        "terreno_id"
    )
    return PuntoAcceso.objects.filter(
        Q(terreno_id__in=managed_terrains)
        | Q(vivienda_id__in=managed_homes)
        | Q(terreno_id__in=managed_home_terrains, vivienda__isnull=True)
    )


def _is_managed_terrain(person, terrain):
    return bool(terrain and terrain.administrador_id == person.pk)


def _person_is_in_managed_terrain(person, target):
    return bool(
        target
        and (
            VinculoVivienda.objects.filter(
                persona=target,
                vivienda__terreno__administrador=person,
            ).exists()
            or VinculoLaboral.objects.filter(
                persona=target,
                terreno__administrador=person,
            ).exists()
        )
    )


def can_manage_resource(user, model, attrs=None, instance=None):
    if user.is_staff:
        return True

    profile = _profile(user)
    if profile is None:
        return False
    person = profile.persona
    values = attrs or {}

    def value(name):
        if name in values:
            return values[name]
        return getattr(instance, name, None) if instance is not None else None

    if model is Terreno:
        return bool(
            instance
            and instance.administrador_id == person.pk
            and (
                "administrador" not in values
                or values["administrador"].pk == person.pk
            )
        )
    if model in (Persona, Usuario, DispositivoAcceso, RegistroAcceso):
        return False
    if model is Vivienda:
        return _is_managed_terrain(person, value("terreno"))
    if model is PuntoAcceso:
        return _is_managed_terrain(person, value("terreno"))
    if model is VinculoLaboral:
        return _is_managed_terrain(person, value("terreno"))
    if model is PermisoPunto:
        labor_link = value("vinculo_laboral")
        access_point = value("punto_acceso")
        return bool(
            labor_link
            and access_point
            and labor_link.terreno_id == access_point.terreno_id
            and _is_managed_terrain(person, labor_link.terreno)
        )
    if model is VinculoVivienda:
        home = value("vivienda")
        if not home:
            return False
        if _is_managed_terrain(person, home.terreno):
            return True
        # El propietario administrador asigna propietarios, arrendatarios y
        # convivientes de su vivienda, pero no reparte ni quita su propio rol:
        # crear, ascender, degradar o eliminar a un propietario administrador
        # queda reservado al administrador del terreno.
        roles = {value("rol")}
        if instance is not None:
            roles.add(instance.rol)
        if VinculoViviendaRol.PROPIETARIO_ADMINISTRADOR in roles:
            return False
        return VinculoVivienda.objects.filter(
            persona=person,
            vivienda=home,
            rol=VinculoViviendaRol.PROPIETARIO_ADMINISTRADOR,
        ).exists()
    if model is CredencialRFID:
        return _person_is_in_managed_terrain(person, value("titular"))
    return False


class ScopedResourcePermission(BasePermission):
    def has_permission(  # pyright: ignore[reportIncompatibleMethodOverride]
        self, request, view
    ):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(  # pyright: ignore[reportIncompatibleMethodOverride]
        self,
        request,
        view,
        obj,
    ):
        if request.method in SAFE_METHODS or request.user.is_staff:
            return True
        return can_manage_resource(request.user, obj.__class__, instance=obj)
