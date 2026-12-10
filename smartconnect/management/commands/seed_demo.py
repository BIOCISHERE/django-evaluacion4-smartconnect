from datetime import datetime, timedelta, timezone as datetime_timezone
from secrets import token_urlsafe

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from smartconnect.models import (
    CambioDuracionAlcance,
    CambioDuracionInvitacion,
    CredencialRFID,
    CredencialRFIDEstado,
    DispositivoAcceso,
    Invitacion,
    InvitacionEstado,
    Persona,
    PermisoPunto,
    PuntoAcceso,
    RegistroAcceso,
    RegistroAccesoMedio,
    RegistroAccesoResultado,
    Terreno,
    Usuario,
    VinculoLaboral,
    VinculoLaboralPerfil,
    VinculoVivienda,
    VinculoViviendaRol,
    Vivienda,
    ViviendaTipo,
)


DEMO_PASSWORD = "DemoSmartConnect2026!"
# Clave local de los lectores simulados. Solo sirve para pruebas locales con DEBUG=True.
DEMO_DEVICE_KEY = "LectorDemoSmartConnect2026"

# Índices de las personas de los escenarios dentro de la lista de 100 personas.
ADMIN = 0
PROPIETARIO_ADMIN = 1
RESIDENTE = 2
SIN_PERMISO = 3
TRABAJADOR = 4
# El operador se agrega después de las 100 personas base (índice 100) para no
# alterar a quién administra cada terreno.
OPERADOR = 100

SCENARIO_PEOPLE = (
    ("Demo Admin", "Terreno"),
    ("Demo Propietario", "Administrador"),
    ("Demo Residente", "Autorizado"),
    ("Demo Residente", "Sin Permiso"),
    ("Demo Trabajador", "Autorizado"),
)
SCENARIO_ACCOUNTS = (
    ("demo_admin_terreno", ADMIN),
    ("demo_propietario_admin", PROPIETARIO_ADMIN),
    ("demo_residente_autorizado", RESIDENTE),
    ("demo_residente_sin_permiso", SIN_PERMISO),
    ("demo_trabajador", TRABAJADOR),
    ("demo_operador", OPERADOR),
)
SEED_ACCESS_START = datetime(2026, 12, 1, 12, tzinfo=datetime_timezone.utc)

# Terreno demo 001 concentra los escenarios de prueba:
#   Acceso demo 001: portón vehicular común
#   Acceso demo 002: puerta peatonal común
#   Acceso demo 003: puerta privada de Vivienda demo 001
#   Acceso demo 004: puerta privada de Vivienda demo 002
SCENARIO_POINTS = (
    ("Vehicular", "Común", None),
    ("Peatonal", "Común", None),
    ("Peatonal", "Privado", 0),
    ("Peatonal", "Privado", 1),
)

MOTIVO_RESIDENTE = "Residente vinculado a la vivienda del acceso."
MOTIVO_TRABAJADOR = "Trabajador con permiso vigente para el acceso."
MOTIVO_SIN_PERMISO = "La persona no tiene autorización para este acceso."
MOTIVO_UID_DESCONOCIDO = "Credencial no reconocida."
MOTIVO_CREDENCIAL_BLOQUEADA = "Credencial bloqueada."
MOTIVO_INVITACION_VIGENTE = "Invitación vigente"
MOTIVO_QR_DESCONOCIDO = "Código QR no reconocido."
MOTIVO_QR_REVOCADA = "Invitación revocada."
MOTIVO_QR_VENCIDA = "Invitación vencida."

# Invitaciones del propietario administrador (nombre del invitado como clave).
INVITADO_VIGENTE = "Invitado Vigente Demo"
INVITADO_UTILIZADO = "Invitado Utilizado Demo"
INVITADO_REVOCADO = "Invitado Revocado Demo"
INVITADO_VENCIDO = "Invitado Vencido Demo"
# La invitación vigente se emite al sembrar y el administrador la ajusta a 24 h
# (queda registrado en la auditoría), para que sirva en la demostración local.
DURACION_VIGENTE_DEMO = 1440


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
            self._seed_relationships(people, terrains, homes, points)
            readers = self._seed_credentials_and_readers(people, points)
            self._seed_access_records(people, points)
            self._seed_uid_records(people, points, readers)
            vigente = self._seed_invitations(people, terrains, points)
            self._seed_accounts(people)

        self.stdout.write(
            self.style.SUCCESS(
                "Semillas listas: 100 personas (más el operador), terrenos, viviendas y puntos "
                f"de acceso; {RegistroAcceso.objects.count()} intentos de acceso "
                f"(móvil, UID y QR), {Invitacion.objects.count()} invitaciones y "
                "escenarios de prueba configurados."
            )
        )
        self.stdout.write(f"Contraseña local de las cuentas demo: {DEMO_PASSWORD}")
        self.stdout.write(f"Clave local de los lectores demo: {DEMO_DEVICE_KEY}")
        estado = "vigente" if vigente.esta_vigente(timezone.now()) else "no vigente"
        self.stdout.write(
            f"Invitación demo ({estado}, acceso {vigente.acceso_id}): "
            f"codigo_qr={vigente.codigo_qr}"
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
        operator, _ = Persona.objects.get_or_create(
            nombre="Demo Operador",
            apellido="Terreno",
        )
        people.append(operator)
        return people

    def _seed_terrains(self, people):
        terrains = []
        for number in range(1, 101):
            # Solo el administrador demo administra un terreno de los escenarios;
            # los demás terrenos se reparten entre personas genéricas.
            if number == 1:
                administrator = people[ADMIN]
            else:
                administrator = people[len(SCENARIO_PEOPLE) + (number % 95)]
            terrain, _ = Terreno.objects.update_or_create(
                nombre=f"Terreno demo {number:03d}",
                defaults={"administrador": administrator},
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
                    "tipo": (
                        ViviendaTipo.CASA if number % 2 else ViviendaTipo.DEPARTAMENTO
                    ),
                },
            )
            homes.append(home)
        return homes

    def _seed_access_points(self, terrains, homes):
        points = []
        for number, (tipo, uso, home_index) in enumerate(SCENARIO_POINTS, start=1):
            point, _ = PuntoAcceso.objects.update_or_create(
                nombre=f"Acceso demo {number:03d}",
                defaults={
                    "terreno": terrains[0],
                    "vivienda": homes[home_index] if home_index is not None else None,
                    "tipo": tipo,
                    "uso": uso,
                    "activo": True,
                },
            )
            points.append(point)

        for number in range(len(SCENARIO_POINTS) + 1, 101):
            point, _ = PuntoAcceso.objects.get_or_create(
                nombre=f"Acceso demo {number:03d}",
                defaults={
                    "terreno": terrains[number - len(SCENARIO_POINTS)],
                    "vivienda": None,
                    "tipo": "Peatonal",
                    "uso": "Común",
                },
            )
            points.append(point)
        return points

    def _seed_relationships(self, people, terrains, homes, points):
        for person_index, home_index, role in (
            (PROPIETARIO_ADMIN, 0, VinculoViviendaRol.PROPIETARIO_ADMINISTRADOR),
            (RESIDENTE, 0, VinculoViviendaRol.ARRENDATARIO),
            (SIN_PERMISO, 1, VinculoViviendaRol.ARRENDATARIO),
        ):
            VinculoVivienda.objects.update_or_create(
                persona=people[person_index],
                vivienda=homes[home_index],
                defaults={"rol": role},
            )

        # El trabajador no tiene vivienda: solo puede usar el portón vehicular.
        employment, _ = VinculoLaboral.objects.update_or_create(
            persona=people[TRABAJADOR],
            terreno=terrains[0],
            defaults={"funcion": "Conserje", "activo": True},
        )
        PermisoPunto.objects.get_or_create(
            vinculo_laboral=employment,
            punto_acceso=points[0],
        )

        # Operador: consulta los maestros de Terreno demo 001 (solo lectura).
        # No tiene permisos de punto, así que no ingresa por ninguna puerta.
        VinculoLaboral.objects.update_or_create(
            persona=people[OPERADOR],
            terreno=terrains[0],
            defaults={
                "funcion": "Operador de portería",
                "perfil": VinculoLaboralPerfil.OPERADOR,
                "activo": True,
            },
        )

    def _seed_credentials_and_readers(self, people, points):
        for uid, person_index, estado in (
            ("RFID-DEMO-RESIDENTE", RESIDENTE, CredencialRFIDEstado.ACTIVA),
            ("RFID-DEMO-BLOQUEADA", RESIDENTE, CredencialRFIDEstado.BLOQUEADA),
            ("RFID-DEMO-SIN-PERMISO", SIN_PERMISO, CredencialRFIDEstado.ACTIVA),
            ("RFID-DEMO-TRABAJADOR", TRABAJADOR, CredencialRFIDEstado.ACTIVA),
        ):
            CredencialRFID.objects.update_or_create(
                uid=uid,
                defaults={"titular": people[person_index], "estado": estado},
            )

        readers = {}
        for point, name in (
            (points[0], "Lector demo portón"),
            (points[2], "Lector demo vivienda 001"),
        ):
            reader, created = DispositivoAcceso.objects.get_or_create(
                punto_acceso=point,
                nombre=name,
                defaults={"clave_hash": make_password(DEMO_DEVICE_KEY)},
            )
            if not created and (
                not reader.activo
                or not check_password(DEMO_DEVICE_KEY, reader.clave_hash)
            ):
                reader.activo = True
                reader.clave_hash = make_password(DEMO_DEVICE_KEY)
                reader.save(update_fields=("activo", "clave_hash"))
            readers[point.pk] = reader
        return readers

    def _seed_access_records(self, people, points):
        records = []
        for number in range(15):
            allowed = number % 3 != 0
            records.append(
                (
                    people[RESIDENTE],
                    points[2] if allowed else points[3],
                    SEED_ACCESS_START + timedelta(minutes=number * 5),
                    RegistroAccesoResultado.PERMITIDO
                    if allowed
                    else RegistroAccesoResultado.DENEGADO,
                    MOTIVO_RESIDENTE if allowed else MOTIVO_SIN_PERMISO,
                )
            )
        records += [
            (
                people[SIN_PERMISO],
                points[2],
                SEED_ACCESS_START + timedelta(hours=1),
                RegistroAccesoResultado.DENEGADO,
                MOTIVO_SIN_PERMISO,
            ),
            (
                people[TRABAJADOR],
                points[0],
                SEED_ACCESS_START + timedelta(hours=1, minutes=5),
                RegistroAccesoResultado.PERMITIDO,
                MOTIVO_TRABAJADOR,
            ),
            (
                people[TRABAJADOR],
                points[2],
                SEED_ACCESS_START + timedelta(hours=1, minutes=10),
                RegistroAccesoResultado.DENEGADO,
                MOTIVO_SIN_PERMISO,
            ),
        ]
        for person, point, timestamp, result, reason in records:
            RegistroAcceso.objects.get_or_create(
                punto_acceso=point,
                fecha_hora=timestamp,
                medio=RegistroAccesoMedio.MOVIL,
                persona=person,
                defaults={"resultado": result, "motivo": reason},
            )

    def _seed_uid_records(self, people, points, readers):
        """Intentos por UID: credencial activa, bloqueada y UID desconocido."""
        credentials = {c.uid: c for c in CredencialRFID.objects.filter(uid__startswith="RFID-DEMO-")}
        start = SEED_ACCESS_START + timedelta(hours=2)
        for minutes, point, uid, person, result, reason in (
            (0, points[2], "RFID-DEMO-RESIDENTE", people[RESIDENTE],
             RegistroAccesoResultado.PERMITIDO, MOTIVO_RESIDENTE),
            (5, points[2], "RFID-DEMO-BLOQUEADA", people[RESIDENTE],
             RegistroAccesoResultado.DENEGADO, MOTIVO_CREDENCIAL_BLOQUEADA),
            (10, points[0], "RFID-DEMO-TRABAJADOR", people[TRABAJADOR],
             RegistroAccesoResultado.PERMITIDO, MOTIVO_TRABAJADOR),
            (15, points[0], "RFID-DEMO-DESCONOCIDA", None,
             RegistroAccesoResultado.DENEGADO, MOTIVO_UID_DESCONOCIDO),
        ):
            RegistroAcceso.objects.get_or_create(
                punto_acceso=point,
                fecha_hora=start + timedelta(minutes=minutes),
                medio=RegistroAccesoMedio.UID,
                uid_recibido=uid,
                defaults={
                    "persona": person,
                    "credencial": credentials.get(uid),
                    "dispositivo": readers[point.pk],
                    "resultado": result,
                    "motivo": reason,
                },
            )

    def _seed_invitations(self, people, terrains, points):
        """Invitaciones del propietario administrador en cada estado y sus intentos QR."""
        owner = people[PROPIETARIO_ADMIN]
        admin = people[ADMIN]
        door = points[2]  # puerta privada de Vivienda demo 001
        start = SEED_ACCESS_START + timedelta(hours=3)
        duration = terrains[0].duracion_invitacion_minutos

        def invitation(nombre, emitida_en, **extra):
            invitacion, _ = Invitacion.objects.get_or_create(
                solicitante=owner,
                nombre_invitado=nombre,
                defaults={
                    "acceso": door,
                    "codigo_qr": token_urlsafe(32),
                    "emitida_en": emitida_en,
                    "duracion_minutos": duration,
                    "vence_en": Invitacion.calcular_vencimiento(emitida_en, duration),
                    **extra,
                },
            )
            return invitacion

        def qr_record(invitacion, fecha_hora, result, reason):
            RegistroAcceso.objects.get_or_create(
                punto_acceso=door,
                fecha_hora=fecha_hora,
                medio=RegistroAccesoMedio.QR,
                invitacion=invitacion,
                defaults={"resultado": result, "motivo": reason},
            )

        used = invitation(
            INVITADO_UTILIZADO,
            start,
            estado=InvitacionEstado.UTILIZADA,
            utilizada_en=start + timedelta(minutes=10),
        )
        qr_record(used, used.utilizada_en, RegistroAccesoResultado.PERMITIDO, MOTIVO_INVITACION_VIGENTE)

        revoked = invitation(
            INVITADO_REVOCADO,
            start + timedelta(minutes=20),
            estado=InvitacionEstado.REVOCADA,
            revocada_en=start + timedelta(minutes=25),
            revocada_por=owner,
        )
        qr_record(revoked, start + timedelta(minutes=30), RegistroAccesoResultado.DENEGADO, MOTIVO_QR_REVOCADA)

        # Vencida: emitida en el pasado y nunca canjeada (el estado sigue "vigente").
        expired = invitation(INVITADO_VENCIDO, start + timedelta(minutes=40))
        qr_record(expired, expired.vence_en + timedelta(minutes=5), RegistroAccesoResultado.DENEGADO, MOTIVO_QR_VENCIDA)

        # Código desconocido: intento denegado sin persona ni invitación.
        qr_record(None, start + timedelta(hours=1, minutes=30), RegistroAccesoResultado.DENEGADO, MOTIVO_QR_DESCONOCIDO)

        current = invitation(INVITADO_VIGENTE, timezone.now())
        if current.duracion_minutos != DURACION_VIGENTE_DEMO and not current.cambios_duracion.exists():
            anterior = current.duracion_minutos
            current.duracion_minutos = DURACION_VIGENTE_DEMO
            current.vence_en = Invitacion.calcular_vencimiento(current.emitida_en, DURACION_VIGENTE_DEMO)
            current.save(update_fields=("duracion_minutos", "vence_en"))
            CambioDuracionInvitacion.objects.create(
                alcance=CambioDuracionAlcance.INVITACION,
                terreno=terrains[0],
                invitacion=current,
                cambiado_por=admin,
                fecha_hora=timezone.now(),
                valor_anterior=anterior,
                valor_nuevo=DURACION_VIGENTE_DEMO,
            )
        return current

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
