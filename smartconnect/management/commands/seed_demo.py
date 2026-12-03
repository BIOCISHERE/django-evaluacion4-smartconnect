from datetime import datetime, timedelta, timezone as datetime_timezone

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from smartconnect.models import (
    Persona,
    PermisoPunto,
    PuntoAcceso,
    RegistroAcceso,
    RegistroAccesoCanal,
    RegistroAccesoResultado,
    Terreno,
    Usuario,
    VinculoLaboral,
    VinculoVivienda,
    Vivienda,
)


DEMO_PASSWORD = "DemoSmartConnect2026!"
SCENARIO_PEOPLE = (
    ("Demo Admin", "Terreno"),
    ("Demo Residente", "Autorizado"),
    ("Demo Residente", "Sin Permiso"),
    ("Demo Trabajador", "Autorizado"),
)
SCENARIO_ACCOUNTS = (
    ("demo_admin_terreno", 0),
    ("demo_residente_autorizado", 1),
    ("demo_residente_sin_permiso", 2),
    ("demo_trabajador", 3),
)
SEED_ACCESS_START = datetime(2026, 12, 1, 12, tzinfo=datetime_timezone.utc)


class Command(BaseCommand):
    help = "Crea datos ficticios reproducibles para demostrar SmartConnect."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("seed_demo solo se puede ejecutar con DEBUG=True.")

        with transaction.atomic():
            people = self._seed_people()
            terrains = self._seed_terrains(people)
            homes = self._seed_homes(terrains)
            points = self._seed_access_points(terrains, homes)
            self._seed_access_relationships(people, terrains, homes, points)
            self._seed_access_records(people, points)
            self._seed_accounts(people)

        self.stdout.write(
            self.style.SUCCESS(
                "Semillas listas: 100 personas, terrenos, viviendas y puntos "
                "de acceso; 14 intentos de acceso y escenarios de prueba "
                "configurados."
            )
        )
        self.stdout.write(
            f"Contraseña local de las cuentas demo: {DEMO_PASSWORD}"
        )

    def _seed_people(self):
        people = []
        for number in range(1, 101):
            if number <= len(SCENARIO_PEOPLE):
                nombre, apellido = SCENARIO_PEOPLE[number - 1]
            else:
                nombre, apellido = "Demo Persona", f"{number:03d}"
            person, _ = Persona.objects.get_or_create(
                nombre=nombre,
                apellido=apellido,
            )
            people.append(person)
        return people

    def _seed_terrains(self, people):
        terrains = []
        for number in range(1, 101):
            terrain, _ = Terreno.objects.get_or_create(
                nombre=f"Terreno demo {number:03d}",
                defaults={"administrador": people[number - 1]},
            )
            terrains.append(terrain)
        return terrains

    def _seed_homes(self, terrains):
        homes = []
        for number in range(1, 101):
            terrain_number = 1 if number <= 2 else number - 1
            home, _ = Vivienda.objects.get_or_create(
                identificador=f"Vivienda demo {number:03d}",
                defaults={
                    "terreno": terrains[terrain_number - 1],
                    "tipo": "Casa",
                },
            )
            homes.append(home)
        return homes

    def _seed_access_points(self, terrains, homes):
        points = []
        for number in range(1, 101):
            terrain_number = 1 if number <= 2 else number - 1
            point, _ = PuntoAcceso.objects.get_or_create(
                nombre=f"Acceso demo {number:03d}",
                defaults={
                    "terreno": terrains[terrain_number - 1],
                    "vivienda": homes[number - 1],
                    "tipo": "Peatonal",
                    "uso": "Principal",
                },
            )
            points.append(point)
        return points

    def _seed_access_relationships(self, people, terrains, homes, points):
        VinculoVivienda.objects.get_or_create(
            persona=people[1],
            vivienda=homes[0],
            defaults={"rol": "conviviente"},
        )
        VinculoVivienda.objects.get_or_create(
            persona=people[2],
            vivienda=homes[1],
            defaults={"rol": "conviviente"},
        )
        employment, _ = VinculoLaboral.objects.get_or_create(
            persona=people[3],
            terreno=terrains[0],
            defaults={"funcion": "Conserje", "activo": True},
        )
        PermisoPunto.objects.get_or_create(
            vinculo_laboral=employment,
            punto_acceso=points[0],
        )

    def _seed_access_records(self, people, points):
        for number in range(12):
            allowed = number % 3 != 0
            RegistroAcceso.objects.get_or_create(
                punto_acceso=points[0] if allowed else points[1],
                fecha_hora=SEED_ACCESS_START + timedelta(minutes=number * 5),
                canal=RegistroAccesoCanal.APP,
                persona=people[1],
                defaults={
                    "resultado": (
                        RegistroAccesoResultado.PERMITIDO
                        if allowed
                        else RegistroAccesoResultado.DENEGADO
                    ),
                    "motivo_denegacion": (
                        None if allowed else "Sin permiso para esta vivienda."
                    ),
                },
            )

        scenario_records = (
            (
                people[2],
                points[0],
                SEED_ACCESS_START + timedelta(hours=1),
                RegistroAccesoResultado.DENEGADO,
                "Sin permiso para este punto.",
            ),
            (
                people[3],
                points[0],
                SEED_ACCESS_START + timedelta(hours=1, minutes=5),
                RegistroAccesoResultado.PERMITIDO,
                None,
            ),
        )
        for person, point, timestamp, result, reason in scenario_records:
            RegistroAcceso.objects.get_or_create(
                punto_acceso=point,
                fecha_hora=timestamp,
                canal=RegistroAccesoCanal.APP,
                persona=person,
                defaults={
                    "resultado": result,
                    "motivo_denegacion": reason,
                },
            )

    def _seed_accounts(self, people):
        user_model = get_user_model()
        for username, person_index in SCENARIO_ACCOUNTS:
            person = people[person_index]
            account, _ = user_model._default_manager.get_or_create(
                username=username,
                defaults={
                    "email": "",
                    "first_name": person.nombre,
                    "last_name": person.apellido,
                },
            )
            account.set_password(DEMO_PASSWORD)
            account.save(update_fields=("password",))
            profile, created = Usuario.objects.get_or_create(
                cuenta=account,
                defaults={"persona": person},
            )
            if not created and profile.persona_id != person.pk:
                raise CommandError(
                    f"La cuenta {username} ya está vinculada a otra persona."
                )
