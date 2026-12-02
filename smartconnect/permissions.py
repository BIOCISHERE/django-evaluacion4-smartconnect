from django.db.models import Q
from django.utils import timezone
from rest_framework.permissions import BasePermission, SAFE_METHODS

from .models import (
    CredencialRFID,
    DispositivoAcceso,
    Persona,
    PermisoPunto,
    PuntoAcceso,
    RegistroAcceso,
    Terreno,
    Usuario,
    VinculoLaboral,
    VinculoVivienda,
    VinculoViviendaRol,
    Visita,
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
    own_visit_homes = Visita.objects.filter(
        visitante_id=person.pk,
        fecha_hora_registro__lte=timezone.now(),
        fecha_hora_salida__isnull=True,
    ).values("vivienda_destino_id")
    own_visit_terrains = Vivienda.objects.filter(
        pk__in=own_visit_homes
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
        | Q(vivienda_id__in=own_visit_homes)
        | Q(terreno_id__in=own_visit_terrains, vivienda__isnull=True)
        | Q(pk__in=active_work_points)
    ).values("pk")

    model = queryset.model
    if model is Persona:
        return queryset.filter(
            Q(pk=person.pk)
            | Q(vinculos_vivienda__vivienda_id__in=managed_homes)
            | Q(vinculos_vivienda__vivienda__terreno_id__in=managed_terrains)
            | Q(vinculos_laborales__terreno_id__in=managed_terrains)
            | Q(visitas__vivienda_destino__terreno_id__in=managed_terrains)
        ).distinct()
    if model is Terreno:
        return queryset.filter(
            Q(administrador_id=person.pk)
            | Q(pk__in=resident_terrains)
            | Q(pk__in=own_work_terrains)
            | Q(pk__in=own_visit_terrains)
        ).distinct()
    if model is Vivienda:
        return queryset.filter(
            Q(pk__in=own_homes)
            | Q(pk__in=managed_homes)
            | Q(terreno_id__in=managed_terrains)
            | Q(pk__in=own_visit_homes)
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
    if model is Visita:
        return queryset.filter(
            Q(visitante_id=person.pk)
            | Q(registrada_por_id=profile.pk)
            | Q(vivienda_destino_id__in=managed_homes)
            | Q(vivienda_destino__terreno_id__in=managed_terrains)
        ).distinct()
    if model is RegistroAcceso:
        return queryset.filter(
            Q(persona_id=person.pk)
            | Q(punto_acceso__terreno_id__in=managed_terrains)
            | Q(punto_acceso__vivienda_id__in=managed_homes)
            | Q(punto_acceso__vivienda_id__in=own_homes)
        ).distinct()
    if model in (Usuario, DispositivoAcceso):
        return queryset.none()
    return queryset.none()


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
            or Visita.objects.filter(
                visitante=target,
                vivienda_destino__terreno__administrador=person,
                fecha_hora_registro__lte=timezone.now(),
                fecha_hora_salida__isnull=True,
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
        return bool(
            home
            and (
                _is_managed_terrain(person, home.terreno)
                or VinculoVivienda.objects.filter(
                    persona=person,
                    vivienda=home,
                    rol=VinculoViviendaRol.PROPIETARIO_ADMINISTRADOR,
                ).exists()
            )
        )
    if model is Visita:
        home = value("vivienda_destino")
        return bool(
            home
            and (
                _is_managed_terrain(person, home.terreno)
                or VinculoVivienda.objects.filter(
                    persona=person,
                    vivienda=home,
                    rol=VinculoViviendaRol.PROPIETARIO_ADMINISTRADOR,
                ).exists()
            )
        )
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
