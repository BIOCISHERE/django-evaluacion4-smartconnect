from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient, APITestCase

from .models import (
    CredencialRFID,
    DispositivoAcceso,
    Persona,
    PermisoPunto,
    PuntoAcceso,
    RegistroAcceso,
    RegistroAccesoResultado,
    Terreno,
    Usuario,
    VinculoLaboral,
    VinculoVivienda,
    Visita,
    Vivienda,
)


class AuthenticatedAPITestCase(APITestCase):
    def setUp(self):
        self.auth_user = get_user_model().objects.create_user(
            username="api-test-user",
            password="test-password",
            is_staff=True,
        )
        self.client.force_authenticate(user=self.auth_user)


class MasterResourceApiTests(AuthenticatedAPITestCase):
    def setUp(self):
        super().setUp()
        self.administrador = Persona.objects.create(
            nombre="Ana",
            apellido="Pérez",
        )
        self.trabajador = Persona.objects.create(
            nombre="Luis",
            apellido="Gómez",
        )
        self.terreno = Terreno.objects.create(
            nombre="Terreno Norte",
            administrador=self.administrador,
        )
        self.otro_terreno = Terreno.objects.create(
            nombre="Terreno Sur",
            administrador=self.administrador,
        )
        self.vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="Casa",
        )

    def test_terreno_crud(self):
        url = "/api/terrenos/"
        response = self.client.post(
            url,
            {"nombre": "Terreno Nuevo", "administrador": self.administrador.pk},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        detail_url = f"{url}{response.data['id']}/"
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_200_OK)

        update_response = self.client.patch(
            detail_url,
            {"nombre": "Terreno Actualizado"},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data["nombre"], "Terreno Actualizado")

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)

    def test_terreno_delete_with_related_records_returns_conflict(self):
        url = f"/api/terrenos/{self.terreno.pk}/"

        response = self.client.delete(url)

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("detail", response.data)

    def test_persona_delete_with_related_records_returns_conflict(self):
        response = self.client.delete(f"/api/personas/{self.administrador.pk}/")

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertIn("detail", response.data)

    def test_vivienda_crud_and_refuses_terrain_change_with_access_point(self):
        url = "/api/viviendas/"
        response = self.client.post(
            url,
            {
                "terreno": self.terreno.pk,
                "identificador": "Casa 2",
                "tipo": "Casa",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        detail_url = f"{url}{response.data['id']}/"
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_200_OK)

        update_response = self.client.patch(
            detail_url,
            {"identificador": "Casa 2A"},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data["identificador"], "Casa 2A")

        point_response = self.client.post(
            "/api/puntos-acceso/",
            {
                "terreno": self.terreno.pk,
                "vivienda": response.data["id"],
                "nombre": "Acceso de Casa 2",
                "tipo": "Peatonal",
                "uso": "Privado",
            },
            format="json",
        )
        self.assertEqual(point_response.status_code, status.HTTP_201_CREATED)
        invalid_move = self.client.patch(
            detail_url,
            {"terreno": self.otro_terreno.pk},
            format="json",
        )
        self.assertEqual(invalid_move.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("terreno", invalid_move.data)

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)

    def test_punto_acceso_crud_validates_terrain_and_optional_vivienda(self):
        url = "/api/puntos-acceso/"
        response = self.client.post(
            url,
            {
                "terreno": self.terreno.pk,
                "vivienda": self.vivienda.pk,
                "nombre": "Entrada",
                "tipo": "Peatonal",
                "uso": "Principal",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        detail_url = f"{url}{response.data['id']}/"
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_200_OK)

        update_response = self.client.patch(
            detail_url,
            {"uso": "Restringido"},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data["uso"], "Restringido")

        invalid_vivienda = self.client.post(
            url,
            {
                "terreno": self.otro_terreno.pk,
                "vivienda": self.vivienda.pk,
                "nombre": "Acceso inválido",
                "tipo": "Peatonal",
                "uso": "Principal",
            },
            format="json",
        )
        self.assertEqual(invalid_vivienda.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("vivienda", invalid_vivienda.data)

        invalid_move = self.client.patch(
            detail_url,
            {"terreno": self.otro_terreno.pk},
            format="json",
        )
        self.assertEqual(invalid_move.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("vivienda", invalid_move.data)

        shared_access = self.client.post(
            url,
            {
                "terreno": self.terreno.pk,
                "vivienda": None,
                "nombre": "Portón común",
                "tipo": "Vehicular",
                "uso": "Común",
            },
            format="json",
        )
        self.assertEqual(shared_access.status_code, status.HTTP_201_CREATED)

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)

    def test_vinculo_laboral_crud(self):
        url = "/api/vinculos-laborales/"
        response = self.client.post(
            url,
            {
                "persona": self.trabajador.pk,
                "terreno": self.terreno.pk,
                "funcion": "Conserje",
                "activo": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        detail_url = f"{url}{response.data['id']}/"
        self.assertEqual(self.client.get(url).status_code, status.HTTP_200_OK)
        self.assertEqual(self.client.get(detail_url).status_code, status.HTTP_200_OK)

        update_response = self.client.patch(
            detail_url,
            {"activo": False},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertFalse(update_response.data["activo"])

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)


class PersonaApiTests(AuthenticatedAPITestCase):
    list_url = "/api/personas/"

    def test_create_and_list_personas(self):
        response = self.client.post(
            self.list_url,
            {"nombre": "Ana", "apellido": "Pérez"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["nombre"], "Ana")
        self.assertEqual(response.data["apellido"], "Pérez")

        list_response = self.client.get(self.list_url)

        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data), 1)

    def test_retrieve_update_and_delete_persona(self):
        create_response = self.client.post(
            self.list_url,
            {"nombre": "Ana", "apellido": "Pérez"},
            format="json",
        )
        detail_url = f"{self.list_url}{create_response.data['id']}/"

        retrieve_response = self.client.get(detail_url)
        self.assertEqual(retrieve_response.status_code, status.HTTP_200_OK)

        update_response = self.client.patch(
            detail_url,
            {"apellido": "García"},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data["apellido"], "García")

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            self.client.get(detail_url).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_nombre_and_apellido_are_required_and_limited_to_100_characters(self):
        missing_apellido = self.client.post(
            self.list_url,
            {"nombre": "Ana"},
            format="json",
        )
        too_long_nombre = self.client.post(
            self.list_url,
            {"nombre": "A" * 101, "apellido": "Pérez"},
            format="json",
        )

        self.assertEqual(missing_apellido.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("apellido", missing_apellido.data)
        self.assertEqual(too_long_nombre.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("nombre", too_long_nombre.data)


class CredencialRFIDApiTests(AuthenticatedAPITestCase):
    list_url = "/api/credenciales-rfid/"

    def setUp(self):
        super().setUp()
        self.titular = Persona.objects.create(nombre="Ana", apellido="Pérez")

    def test_create_list_and_retrieve_credencial(self):
        response = self.client.post(
            self.list_url,
            {
                "titular": self.titular.pk,
                "uid": "RFID-001",
                "estado": "activa",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["titular"], self.titular.pk)
        self.assertEqual(response.data["uid"], "RFID-001")
        credential_id = response.data["id"]

        list_response = self.client.get(self.list_url)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data), 1)

        detail_response = self.client.get(f"{self.list_url}{credential_id}/")
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.data["estado"], "activa")

    def test_update_and_delete_credencial(self):
        credential = CredencialRFID.objects.create(
            titular=self.titular,
            uid="RFID-002",
            estado="activa",
        )
        detail_url = f"{self.list_url}{credential.pk}/"

        update_response = self.client.patch(
            detail_url,
            {"estado": "suspendida"},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data["estado"], "suspendida")

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            self.client.get(detail_url).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_duplicate_uid_is_rejected(self):
        CredencialRFID.objects.create(
            titular=self.titular,
            uid="RFID-003",
            estado="activa",
        )

        response = self.client.post(
            self.list_url,
            {
                "titular": self.titular.pk,
                "uid": "RFID-003",
                "estado": "activa",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("uid", response.data)


class VinculoViviendaApiTests(AuthenticatedAPITestCase):
    list_url = "/api/vinculos-vivienda/"

    def setUp(self):
        super().setUp()
        self.persona = Persona.objects.create(nombre="Ana", apellido="Pérez")
        self.terreno = Terreno.objects.create(
            nombre="Terreno Norte",
            administrador=self.persona,
        )
        self.vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="Casa",
        )

    def create_vinculo(self):
        return self.client.post(
            self.list_url,
            {
                "persona": self.persona.pk,
                "vivienda": self.vivienda.pk,
                "rol": "arrendatario",
            },
            format="json",
        )

    def test_create_list_and_retrieve_vinculo(self):
        create_response = self.create_vinculo()

        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            create_response.data["id"],
            f"{self.persona.pk}-{self.vivienda.pk}",
        )
        self.assertEqual(create_response.data["rol"], "arrendatario")

        list_response = self.client.get(self.list_url)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data), 1)

        detail_url = f"{self.list_url}{create_response.data['id']}/"
        detail_response = self.client.get(detail_url)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.data["persona"], self.persona.pk)
        self.assertEqual(detail_response.data["vivienda"], self.vivienda.pk)

    def test_update_and_delete_vinculo(self):
        create_response = self.create_vinculo()
        detail_url = f"{self.list_url}{create_response.data['id']}/"

        update_response = self.client.patch(
            detail_url,
            {"rol": "propietario"},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data["rol"], "propietario")

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            self.client.get(detail_url).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_composite_identity_cannot_be_changed_during_update(self):
        create_response = self.create_vinculo()
        another_persona = Persona.objects.create(
            nombre="Luis",
            apellido="Gómez",
        )
        detail_url = f"{self.list_url}{create_response.data['id']}/"

        response = self.client.patch(
            detail_url,
            {"persona": another_persona.pk},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("persona", response.data)

    def test_duplicate_association_and_invalid_role_are_rejected(self):
        self.create_vinculo()
        another_vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 2",
            tipo="Casa",
        )

        duplicate_response = self.create_vinculo()
        invalid_role_response = self.client.post(
            self.list_url,
            {
                "persona": self.persona.pk,
                "vivienda": another_vivienda.pk,
                "rol": "invitado",
            },
            format="json",
        )

        self.assertEqual(duplicate_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(invalid_role_response.status_code, status.HTTP_400_BAD_REQUEST)


class PermisoPuntoApiTests(AuthenticatedAPITestCase):
    list_url = "/api/permisos-punto/"

    def setUp(self):
        super().setUp()
        self.administrador = Persona.objects.create(
            nombre="Ana",
            apellido="Pérez",
        )
        self.trabajador = Persona.objects.create(
            nombre="Luis",
            apellido="Gómez",
        )
        self.terreno = Terreno.objects.create(
            nombre="Terreno Norte",
            administrador=self.administrador,
        )
        self.otro_terreno = Terreno.objects.create(
            nombre="Terreno Sur",
            administrador=self.administrador,
        )
        self.punto_acceso = PuntoAcceso.objects.create(
            terreno=self.terreno,
            nombre="Entrada",
            tipo="Peatonal",
            uso="Principal",
        )
        self.otro_punto_acceso = PuntoAcceso.objects.create(
            terreno=self.terreno,
            nombre="Estacionamiento",
            tipo="Vehicular",
            uso="Privado",
        )
        self.punto_otro_terreno = PuntoAcceso.objects.create(
            terreno=self.otro_terreno,
            nombre="Entrada Sur",
            tipo="Peatonal",
            uso="Principal",
        )
        self.vinculo_laboral = VinculoLaboral.objects.create(
            persona=self.trabajador,
            terreno=self.terreno,
            funcion="Conserje",
        )
        self.vinculo_inactivo = VinculoLaboral.objects.create(
            persona=self.trabajador,
            terreno=self.terreno,
            funcion="Ex conserje",
            activo=False,
        )

    def create_permiso(self):
        return self.client.post(
            self.list_url,
            {
                "vinculo_laboral": self.vinculo_laboral.pk,
                "punto_acceso": self.punto_acceso.pk,
            },
            format="json",
        )

    def test_create_list_and_retrieve_permiso(self):
        create_response = self.create_permiso()

        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(
            create_response.data["id"],
            f"{self.vinculo_laboral.pk}-{self.punto_acceso.pk}",
        )

        list_response = self.client.get(self.list_url)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data), 1)

        detail_url = f"{self.list_url}{create_response.data['id']}/"
        detail_response = self.client.get(detail_url)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            detail_response.data["vinculo_laboral"],
            self.vinculo_laboral.pk,
        )
        self.assertEqual(detail_response.data["punto_acceso"], self.punto_acceso.pk)

    def test_update_replaces_composite_association_and_delete_removes_it(self):
        create_response = self.create_permiso()
        old_detail_url = f"{self.list_url}{create_response.data['id']}/"

        update_response = self.client.patch(
            old_detail_url,
            {"punto_acceso": self.otro_punto_acceso.pk},
            format="json",
        )

        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            update_response.data["id"],
            f"{self.vinculo_laboral.pk}-{self.otro_punto_acceso.pk}",
        )
        self.assertFalse(
            PermisoPunto.objects.filter(
                vinculo_laboral=self.vinculo_laboral,
                punto_acceso=self.punto_acceso,
            ).exists()
        )

        new_detail_url = f"{self.list_url}{update_response.data['id']}/"
        delete_response = self.client.delete(new_detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            self.client.get(new_detail_url).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_inactive_vinculo_and_different_terreno_are_rejected(self):
        inactive_response = self.client.post(
            self.list_url,
            {
                "vinculo_laboral": self.vinculo_inactivo.pk,
                "punto_acceso": self.punto_acceso.pk,
            },
            format="json",
        )
        different_terreno_response = self.client.post(
            self.list_url,
            {
                "vinculo_laboral": self.vinculo_laboral.pk,
                "punto_acceso": self.punto_otro_terreno.pk,
            },
            format="json",
        )

        self.assertEqual(inactive_response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("vinculo_laboral", inactive_response.data)
        self.assertEqual(
            different_terreno_response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )
        self.assertIn("punto_acceso", different_terreno_response.data)

    def test_duplicate_permission_is_rejected(self):
        self.create_permiso()

        response = self.create_permiso()

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("non_field_errors", response.data)


class VisitaApiTests(AuthenticatedAPITestCase):
    list_url = "/api/visitas/"

    def setUp(self):
        super().setUp()
        self.visitante = Persona.objects.create(
            nombre="Sofía",
            apellido="Díaz",
        )
        self.administrador = Persona.objects.create(
            nombre="Ana",
            apellido="Pérez",
        )
        self.terreno = Terreno.objects.create(
            nombre="Terreno Norte",
            administrador=self.administrador,
        )
        self.vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="Casa",
        )
        account = get_user_model().objects.create_user(username="registrador")
        self.registrador = Usuario.objects.create(
            cuenta=account,
            persona=self.administrador,
        )

    def create_visita(self):
        return self.client.post(
            self.list_url,
            {
                "visitante": self.visitante.pk,
                "vivienda_destino": self.vivienda.pk,
                "registrada_por": self.registrador.pk,
                "fecha_hora_registro": "2026-12-01T10:00:00Z",
                "fecha_hora_salida": None,
            },
            format="json",
        )

    def test_create_list_and_retrieve_visita(self):
        create_response = self.create_visita()

        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        visita_id = create_response.data["id"]
        self.assertEqual(create_response.data["visitante"], self.visitante.pk)
        self.assertEqual(
            create_response.data["vivienda_destino"],
            self.vivienda.pk,
        )
        self.assertIsNone(create_response.data["fecha_hora_salida"])

        list_response = self.client.get(self.list_url)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data), 1)

        detail_response = self.client.get(f"{self.list_url}{visita_id}/")
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            detail_response.data["registrada_por"],
            self.registrador.pk,
        )

    def test_update_and_delete_visita(self):
        create_response = self.create_visita()
        detail_url = f"{self.list_url}{create_response.data['id']}/"

        update_response = self.client.patch(
            detail_url,
            {"fecha_hora_salida": "2026-12-01T12:00:00Z"},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            update_response.data["fecha_hora_salida"],
            "2026-12-01T12:00:00Z",
        )

        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertEqual(
            self.client.get(detail_url).status_code,
            status.HTTP_404_NOT_FOUND,
        )


class RegistroAccesoApiTests(AuthenticatedAPITestCase):
    list_url = "/api/registros-acceso/"

    def setUp(self):
        super().setUp()
        self.visitante = Persona.objects.create(
            nombre="Sofía",
            apellido="Díaz",
        )
        self.administrador = Persona.objects.create(
            nombre="Ana",
            apellido="Pérez",
        )
        self.terreno = Terreno.objects.create(
            nombre="Terreno Norte",
            administrador=self.administrador,
        )
        self.vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="Casa",
        )
        self.punto_acceso = PuntoAcceso.objects.create(
            terreno=self.terreno,
            vivienda=self.vivienda,
            nombre="Entrada",
            tipo="Peatonal",
            uso="Principal",
        )
        self.device_key = "reader-test-secret"
        self.device = DispositivoAcceso.objects.create(
            punto_acceso=self.punto_acceso,
            nombre="Lector principal",
            clave_hash=make_password(self.device_key),
        )
        self.credencial = CredencialRFID.objects.create(
            titular=self.visitante,
            uid="RFID-VISITANTE",
            estado="activa",
        )
        self.usuario = Usuario.objects.create(
            cuenta=self.auth_user,
            persona=self.administrador,
        )
        self.visita = Visita.objects.create(
            visitante=self.visitante,
            vivienda_destino=self.vivienda,
            registrada_por=self.usuario,
            fecha_hora_registro=timezone.now(),
        )

    def request_access(self, uid=None):
        return self.client.post(
            "/api/solicitudes-acceso/",
            {
                "punto_acceso": self.punto_acceso.pk,
                "canal": "rfid",
                "uid_recibido": uid or self.credencial.uid,
                "dispositivo": self.device.pk,
            },
            format="json",
            HTTP_X_DEVICE_KEY=self.device_key,
        )

    def test_create_list_and_retrieve_registro_acceso(self):
        create_response = self.request_access()

        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        registro_id = create_response.data["id"]
        self.assertEqual(create_response.data["resultado"], "permitido")
        self.assertEqual(create_response.data["credencial"], self.credencial.pk)
        self.assertEqual(create_response.data["dispositivo"], self.device.pk)
        self.assertEqual(create_response.data["visita"], self.visita.pk)

        list_response = self.client.get(self.list_url)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data), 1)

        detail_response = self.client.get(f"{self.list_url}{registro_id}/")
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.data["punto_acceso"], self.punto_acceso.pk)
        self.assertEqual(detail_response.data["dispositivo"], self.device.pk)
        self.assertEqual(detail_response.data["autorizado_por"], self.usuario.pk)

    def test_access_history_is_read_only_through_the_api(self):
        record = self.request_access()
        detail_url = f"{self.list_url}{record.data['id']}/"

        update_response = self.client.patch(
            detail_url,
            {"resultado": "denegado", "motivo_denegacion": "Cambio"},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        delete_response = self.client.delete(detail_url)
        self.assertEqual(delete_response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(RegistroAcceso.objects.count(), 1)
        device_delete = self.client.delete(
            f"/api/dispositivos-acceso/{self.device.pk}/"
        )
        self.assertEqual(device_delete.status_code, status.HTTP_409_CONFLICT)

    def test_records_cannot_be_forged_through_the_history_endpoint(self):
        response = self.client.post(
            self.list_url,
            {
                "punto_acceso": self.punto_acceso.pk,
                "fecha_hora": "2026-12-01T10:00:00Z",
                "canal": "rfid",
                "resultado": "permitido",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.assertEqual(RegistroAcceso.objects.count(), 0)


class DispositivoAccesoApiTests(AuthenticatedAPITestCase):
    def setUp(self):
        super().setUp()
        persona = Persona.objects.create(nombre="Ana", apellido="Pérez")
        terreno = Terreno.objects.create(nombre="Norte", administrador=persona)
        self.point = PuntoAcceso.objects.create(
            terreno=terreno,
            nombre="Entrada",
            tipo="Peatonal",
            uso="Principal",
        )
        self.other_point = PuntoAcceso.objects.create(
            terreno=terreno,
            nombre="Entrada secundaria",
            tipo="Peatonal",
            uso="Secundario",
        )

    def test_device_key_is_generated_once_hashed_and_rotatable(self):
        response = self.client.post(
            "/api/dispositivos-acceso/",
            {
                "punto_acceso": self.point.pk,
                "nombre": "Lector entrada",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        original_key = response.data["clave"]
        device = DispositivoAcceso.objects.get(pk=response.data["id"])
        self.assertNotEqual(device.clave_hash, original_key)
        self.assertTrue(check_password(original_key, device.clave_hash))

        detail = self.client.get(f"/api/dispositivos-acceso/{device.pk}/")
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertNotIn("clave", detail.data)
        self.assertNotIn("clave_hash", detail.data)

        rotated = self.client.post(
            f"/api/dispositivos-acceso/{device.pk}/rotar-clave/",
        )
        self.assertEqual(rotated.status_code, status.HTTP_200_OK)
        self.assertNotEqual(rotated.data["clave"], original_key)
        device.refresh_from_db()
        self.assertFalse(check_password(original_key, device.clave_hash))
        self.assertTrue(check_password(rotated.data["clave"], device.clave_hash))

        moved = self.client.patch(
            f"/api/dispositivos-acceso/{device.pk}/",
            {"punto_acceso": self.other_point.pk},
            format="json",
        )
        self.assertEqual(moved.status_code, status.HTTP_400_BAD_REQUEST)


class SolicitudAccesoApiTests(AuthenticatedAPITestCase):
    list_url = "/api/solicitudes-acceso/"

    def setUp(self):
        super().setUp()
        self.persona = Persona.objects.create(nombre="Eva", apellido="Rojas")
        self.terreno = Terreno.objects.create(
            nombre="Conjunto Central",
            administrador=self.persona,
        )
        self.otra_terreno = Terreno.objects.create(
            nombre="Conjunto Sur",
            administrador=self.persona,
        )
        self.vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="Casa",
        )
        self.otra_vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 2",
            tipo="Casa",
        )
        self.vivienda_sur = Vivienda.objects.create(
            terreno=self.otra_terreno,
            identificador="Casa 3",
            tipo="Casa",
        )
        self.punto_vivienda = PuntoAcceso.objects.create(
            terreno=self.terreno,
            vivienda=self.vivienda,
            nombre="Puerta Casa 1",
            tipo="Peatonal",
            uso="Privado",
        )
        self.punto_otra_vivienda = PuntoAcceso.objects.create(
            terreno=self.terreno,
            vivienda=self.otra_vivienda,
            nombre="Puerta Casa 2",
            tipo="Peatonal",
            uso="Privado",
        )
        self.punto_comun = PuntoAcceso.objects.create(
            terreno=self.terreno,
            nombre="Portón común",
            tipo="Vehicular",
            uso="Común",
        )
        self.punto_sur = PuntoAcceso.objects.create(
            terreno=self.otra_terreno,
            vivienda=self.vivienda_sur,
            nombre="Portón Sur",
            tipo="Vehicular",
            uso="Privado",
        )
        VinculoVivienda.objects.create(
            persona=self.persona,
            vivienda=self.vivienda,
            rol="conviviente",
        )
        self.profile = Usuario.objects.create(
            cuenta=self.auth_user,
            persona=self.persona,
        )
        self.credencial = CredencialRFID.objects.create(
            titular=self.persona,
            uid="TAG-EVA",
            estado="activa",
        )
        self.readers = {}
        for point in (
            self.punto_vivienda,
            self.punto_otra_vivienda,
            self.punto_comun,
            self.punto_sur,
        ):
            key = f"reader-secret-{point.pk}"
            reader = DispositivoAcceso.objects.create(
                punto_acceso=point,
                nombre=f"Lector {point.pk}",
                clave_hash=make_password(key),
            )
            self.readers[point.pk] = (reader, key)

    def request_rfid(self, point, uid):
        reader, key = self.readers[point.pk]
        return self.client.post(
            self.list_url,
            {
                "punto_acceso": point.pk,
                "canal": "rfid",
                "uid_recibido": uid,
                "dispositivo": reader.pk,
            },
            format="json",
            HTTP_X_DEVICE_KEY=key,
        )

    def test_rfid_grants_home_and_common_access_but_denies_other_points(self):
        for point, expected_result in (
            (self.punto_vivienda, "permitido"),
            (self.punto_comun, "permitido"),
            (self.punto_otra_vivienda, "denegado"),
            (self.punto_sur, "denegado"),
        ):
            with self.subTest(point=point.nombre):
                response = self.request_rfid(point, self.credencial.uid)

                self.assertEqual(response.status_code, status.HTTP_201_CREATED)
                self.assertEqual(response.data["resultado"], expected_result)
                self.assertEqual(response.data["persona"], self.persona.pk)
                self.assertEqual(response.data["credencial"], self.credencial.pk)
                if expected_result == "denegado":
                    self.assertTrue(response.data["motivo_denegacion"])

    def test_unknown_and_inactive_rfid_attempts_are_logged_as_denied(self):
        for uid, expected_person in (
            ("TAG-DESCONOCIDO", None),
            (self.credencial.uid, self.persona.pk),
        ):
            if expected_person is not None:
                self.credencial.estado = "bloqueada"
                self.credencial.save(update_fields=("estado",))
            response = self.request_rfid(self.punto_vivienda, uid)

            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(response.data["resultado"], "denegado")
            self.assertEqual(response.data["uid_recibido"], uid)
            self.assertEqual(response.data["persona"], expected_person)
            self.assertTrue(response.data["motivo_denegacion"])
        self.assertEqual(RegistroAcceso.objects.count(), 2)

    def test_rfid_requires_valid_device_key_and_matching_point(self):
        reader, _ = self.readers[self.punto_vivienda.pk]
        payload = {
            "punto_acceso": self.punto_vivienda.pk,
            "canal": "rfid",
            "uid_recibido": self.credencial.uid,
            "dispositivo": reader.pk,
        }

        missing_key = self.client.post(
            self.list_url,
            payload,
            format="json",
        )
        wrong_key = self.client.post(
            self.list_url,
            payload,
            format="json",
            HTTP_X_DEVICE_KEY="incorrect",
        )
        wrong_point = self.client.post(
            self.list_url,
            {
                **payload,
                "punto_acceso": self.punto_comun.pk,
            },
            format="json",
            HTTP_X_DEVICE_KEY=self.readers[self.punto_vivienda.pk][1],
        )
        reader.activo = False
        reader.save(update_fields=("activo",))
        inactive_reader = self.client.post(
            self.list_url,
            payload,
            format="json",
            HTTP_X_DEVICE_KEY=self.readers[self.punto_vivienda.pk][1],
        )

        self.assertEqual(missing_key.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(wrong_key.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(wrong_point.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(inactive_reader.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(RegistroAcceso.objects.count(), 0)

    def test_app_uses_jwt_person_and_requires_simulated_proximity(self):
        anonymous_app_request = APIClient().post(
            self.list_url,
            {
                "punto_acceso": self.punto_vivienda.pk,
                "canal": "app",
                "proximidad_confirmada": True,
            },
            format="json",
        )
        self.assertEqual(
            anonymous_app_request.status_code,
            status.HTTP_401_UNAUTHORIZED,
        )

        allowed = self.client.post(
            self.list_url,
            {
                "punto_acceso": self.punto_comun.pk,
                "canal": "app",
                "proximidad_confirmada": True,
            },
            format="json",
        )
        denied = self.client.post(
            self.list_url,
            {
                "punto_acceso": self.punto_vivienda.pk,
                "canal": "app",
                "proximidad_confirmada": False,
            },
            format="json",
        )

        self.assertEqual(allowed.status_code, status.HTTP_201_CREATED)
        self.assertEqual(allowed.data["persona"], self.persona.pk)
        self.assertEqual(allowed.data["resultado"], "permitido")
        self.assertEqual(denied.status_code, status.HTTP_201_CREATED)
        self.assertEqual(denied.data["resultado"], "denegado")
        self.assertIn("rango", denied.data["motivo_denegacion"])

        missing_proximity = self.client.post(
            self.list_url,
            {
                "punto_acceso": self.punto_vivienda.pk,
                "canal": "app",
            },
            format="json",
        )
        self.assertEqual(
            missing_proximity.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.profile.delete()
        unlinked_account = self.client.post(
            self.list_url,
            {
                "punto_acceso": self.punto_vivienda.pk,
                "canal": "app",
                "proximidad_confirmada": True,
            },
            format="json",
        )
        self.assertEqual(unlinked_account.status_code, status.HTTP_201_CREATED)
        self.assertEqual(unlinked_account.data["resultado"], "denegado")
        self.assertIsNone(unlinked_account.data["persona"])
        self.assertTrue(unlinked_account.data["motivo_denegacion"])

    def test_active_employment_permission_and_open_visit_grant_access(self):
        worker = Persona.objects.create(nombre="Luis", apellido="Mora")
        employment = VinculoLaboral.objects.create(
            persona=worker,
            terreno=self.terreno,
            funcion="Conserje",
        )
        PermisoPunto.objects.create(
            vinculo_laboral=employment,
            punto_acceso=self.punto_otra_vivienda,
        )
        credential = CredencialRFID.objects.create(
            titular=worker,
            uid="TAG-TRABAJADOR",
            estado="activa",
        )
        worker_response = self.request_rfid(
            self.punto_otra_vivienda,
            credential.uid,
        )
        employment.activo = False
        employment.save(update_fields=("activo",))
        inactive_response = self.request_rfid(
            self.punto_otra_vivienda,
            credential.uid,
        )

        self.assertEqual(worker_response.data["resultado"], "permitido")
        self.assertEqual(inactive_response.data["resultado"], "denegado")

        visitor = Persona.objects.create(nombre="Marta", apellido="Lagos")
        visit_credential = CredencialRFID.objects.create(
            titular=visitor,
            uid="TAG-VISITA",
            estado="activa",
        )
        visit = Visita.objects.create(
            visitante=visitor,
            vivienda_destino=self.vivienda,
            registrada_por=self.profile,
            fecha_hora_registro=timezone.now(),
        )
        visit_response = self.request_rfid(
            self.punto_vivienda,
            visit_credential.uid,
        )
        self.assertEqual(visit_response.data["resultado"], "permitido")
        self.assertEqual(visit_response.data["visita"], visit.pk)
        self.assertEqual(visit_response.data["autorizado_por"], self.profile.pk)

    def test_access_history_can_be_filtered_by_person_terrain_point_and_time(self):
        response = self.request_rfid(self.punto_vivienda, self.credencial.uid)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)

        filtered = self.client.get(
            "/api/registros-acceso/",
            {
                "persona": self.persona.pk,
                "terreno": self.terreno.pk,
                "punto_acceso": self.punto_vivienda.pk,
                "desde": "2020-01-01T00:00:00Z",
                "hasta": "2030-01-01T00:00:00Z",
            },
        )
        self.assertEqual(filtered.status_code, status.HTTP_200_OK)
        self.assertEqual(len(filtered.data), 1)

        invalid_date = self.client.get(
            "/api/registros-acceso/",
            {"desde": "no-es-una-fecha"},
        )
        self.assertEqual(invalid_date.status_code, status.HTTP_400_BAD_REQUEST)

    def test_disabled_point_rejects_rfid_and_app_attempts_without_history(self):
        self.punto_vivienda.activo = False
        self.punto_vivienda.save(update_fields=("activo",))

        rfid_response = self.request_rfid(
            self.punto_vivienda,
            self.credencial.uid,
        )
        app_response = self.client.post(
            "/api/solicitudes-acceso/",
            {
                "punto_acceso": self.punto_vivienda.pk,
                "canal": "app",
                "proximidad_confirmada": True,
            },
            format="json",
        )

        self.assertEqual(rfid_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(app_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(RegistroAcceso.objects.count(), 0)


class IntentoAccesoApiTests(AuthenticatedAPITestCase):
    url = "/api/intentos-acceso/"

    def setUp(self):
        super().setUp()
        self.person = Persona.objects.create(
            nombre="Residente",
            apellido="Autorizado",
        )
        Usuario.objects.create(cuenta=self.auth_user, persona=self.person)
        self.manager = Persona.objects.create(
            nombre="Administradora",
            apellido="Terreno",
        )
        self.terrain = Terreno.objects.create(
            nombre="Terreno intento",
            administrador=self.manager,
        )
        self.home = Vivienda.objects.create(
            terreno=self.terrain,
            identificador="Casa autorizada",
            tipo="Casa",
        )
        self.other_home = Vivienda.objects.create(
            terreno=self.terrain,
            identificador="Casa ajena",
            tipo="Casa",
        )
        self.point = PuntoAcceso.objects.create(
            terreno=self.terrain,
            vivienda=self.home,
            nombre="Acceso autorizado",
            tipo="Peatonal",
            uso="Privado",
        )
        self.other_point = PuntoAcceso.objects.create(
            terreno=self.terrain,
            vivienda=self.other_home,
            nombre="Acceso no autorizado",
            tipo="Peatonal",
            uso="Privado",
        )
        VinculoVivienda.objects.create(
            persona=self.person,
            vivienda=self.home,
            rol="conviviente",
        )

    def test_post_uses_authenticated_person_and_records_both_decisions(self):
        allowed = self.client.post(
            self.url,
            {"acceso": self.point.pk},
            format="json",
        )
        denied = self.client.post(
            self.url,
            {"acceso": self.other_point.pk},
            format="json",
        )

        self.assertEqual(allowed.status_code, status.HTTP_201_CREATED)
        self.assertEqual(allowed.data["persona"], self.person.pk)
        self.assertEqual(allowed.data["punto_acceso"], self.point.pk)
        self.assertEqual(allowed.data["resultado"], "permitido")
        self.assertIsNotNone(allowed.data["fecha_hora"])
        self.assertEqual(denied.status_code, status.HTTP_201_CREATED)
        self.assertEqual(denied.data["resultado"], "denegado")
        self.assertTrue(denied.data["motivo_denegacion"])
        self.assertEqual(RegistroAcceso.objects.count(), 2)

    def test_post_validates_authentication_access_and_client_controlled_fields(self):
        payload = {"acceso": self.point.pk}
        anonymous = APIClient().post(self.url, payload, format="json")
        missing_field = self.client.post(self.url, {}, format="json")
        forged_decision = self.client.post(
            self.url,
            {**payload, "persona": self.manager.pk, "resultado": "permitido"},
            format="json",
        )
        missing_point = self.client.post(
            self.url,
            {"acceso": 999999},
            format="json",
        )

        self.assertEqual(anonymous.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(missing_field.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(forged_decision.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(missing_point.status_code, status.HTTP_404_NOT_FOUND)

        self.point.activo = False
        self.point.save(update_fields=("activo",))
        disabled = self.client.post(self.url, payload, format="json")
        self.assertEqual(disabled.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(RegistroAcceso.objects.count(), 0)

        Usuario.objects.filter(cuenta=self.auth_user).delete()
        unlinked = self.client.post(
            self.url,
            {"acceso": self.other_point.pk},
            format="json",
        )
        self.assertEqual(unlinked.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(RegistroAcceso.objects.count(), 0)

    def test_history_filters_results_and_paginates_in_reverse_chronological_order(self):
        now = timezone.now()
        records = []
        for number in range(12):
            denied = number % 2 == 0
            records.append(
                RegistroAcceso.objects.create(
                    punto_acceso=self.point,
                    fecha_hora=now - timedelta(minutes=number),
                    canal="app",
                    resultado="denegado" if denied else "permitido",
                    persona=self.person,
                    motivo_denegacion="Sin permiso" if denied else None,
                )
            )

        first_page = self.client.get(self.url)
        second_page = self.client.get(self.url, {"page": 2})
        denied_results = self.client.get(self.url, {"resultado": "denegado"})
        combined_filters = self.client.get(
            self.url,
            {
                "persona": self.person.pk,
                "terreno": self.terrain.pk,
                "acceso": self.point.pk,
                "resultado": "denegado",
                "desde": (now - timedelta(hours=1)).isoformat(),
                "hasta": now.isoformat(),
            },
        )

        self.assertEqual(first_page.status_code, status.HTTP_200_OK)
        self.assertEqual(first_page.data["count"], 12)
        self.assertEqual(len(first_page.data["results"]), 10)
        self.assertEqual(
            first_page.data["results"][0]["id"],
            records[0].pk,
        )
        self.assertEqual(second_page.status_code, status.HTTP_200_OK)
        self.assertEqual(len(second_page.data["results"]), 2)
        self.assertEqual(denied_results.data["count"], 6)
        self.assertTrue(
            all(item["resultado"] == "denegado" for item in denied_results.data["results"])
        )
        self.assertEqual(combined_filters.data["count"], 6)


class ScopedRolePermissionApiTests(APITestCase):
    def setUp(self):
        manager_person = Persona.objects.create(
            nombre="Admin",
            apellido="Terreno",
        )
        self.manager_account = get_user_model().objects.create_user(
            username="terrain-manager",
            password="test-password",
        )
        self.manager_profile = Usuario.objects.create(
            cuenta=self.manager_account,
            persona=manager_person,
        )
        self.terrain = Terreno.objects.create(
            nombre="Terreno Administrado",
            administrador=manager_person,
        )

        owner_person = Persona.objects.create(nombre="Dueña", apellido="Casa")
        self.owner_account = get_user_model().objects.create_user(
            username="home-owner",
            password="test-password",
        )
        self.owner_profile = Usuario.objects.create(
            cuenta=self.owner_account,
            persona=owner_person,
        )
        self.home = Vivienda.objects.create(
            terreno=self.terrain,
            identificador="Casa A",
            tipo="Casa",
        )
        VinculoVivienda.objects.create(
            persona=owner_person,
            vivienda=self.home,
            rol="propietario_administrador",
        )

        resident_person = Persona.objects.create(
            nombre="Residente",
            apellido="Casa",
        )
        self.resident_account = get_user_model().objects.create_user(
            username="home-resident",
            password="test-password",
        )
        self.resident_profile = Usuario.objects.create(
            cuenta=self.resident_account,
            persona=resident_person,
        )
        VinculoVivienda.objects.create(
            persona=resident_person,
            vivienda=self.home,
            rol="conviviente",
        )

        self.other_admin = Persona.objects.create(
            nombre="Admin",
            apellido="Otro terreno",
        )
        self.other_terrain = Terreno.objects.create(
            nombre="Otro Terreno",
            administrador=self.other_admin,
        )
        self.other_home = Vivienda.objects.create(
            terreno=self.other_terrain,
            identificador="Casa B",
            tipo="Casa",
        )
        self.target_person = Persona.objects.create(
            nombre="Invitado",
            apellido="Casa",
        )

    def test_terrain_manager_is_scoped_to_their_terrain(self):
        self.client.force_authenticate(self.manager_account)

        homes = self.client.get("/api/viviendas/")
        self.assertEqual(homes.status_code, status.HTTP_200_OK)
        self.assertEqual(
            {home["id"] for home in homes.data},
            {self.home.pk},
        )

        own_point = self.client.post(
            "/api/puntos-acceso/",
            {
                "terreno": self.terrain.pk,
                "nombre": "Entrada propia",
                "tipo": "Peatonal",
                "uso": "Principal",
            },
            format="json",
        )
        foreign_point = self.client.post(
            "/api/puntos-acceso/",
            {
                "terreno": self.other_terrain.pk,
                "nombre": "Entrada ajena",
                "tipo": "Peatonal",
                "uso": "Principal",
            },
            format="json",
        )

        self.assertEqual(own_point.status_code, status.HTTP_201_CREATED)
        self.assertEqual(foreign_point.status_code, status.HTTP_403_FORBIDDEN)

    def test_home_administrator_can_manage_only_their_home_links_and_visits(self):
        self.client.force_authenticate(self.owner_account)

        link = self.client.post(
            "/api/vinculos-vivienda/",
            {
                "persona": self.target_person.pk,
                "vivienda": self.home.pk,
                "rol": "conviviente",
            },
            format="json",
        )
        foreign_link = self.client.post(
            "/api/vinculos-vivienda/",
            {
                "persona": self.target_person.pk,
                "vivienda": self.other_home.pk,
                "rol": "conviviente",
            },
            format="json",
        )
        visit = self.client.post(
            "/api/visitas/",
            {
                "visitante": self.target_person.pk,
                "vivienda_destino": self.home.pk,
                "registrada_por": self.manager_profile.pk,
                "fecha_hora_registro": "2026-12-01T10:00:00Z",
            },
            format="json",
        )
        foreign_visit = self.client.post(
            "/api/visitas/",
            {
                "visitante": self.target_person.pk,
                "vivienda_destino": self.other_home.pk,
                "registrada_por": self.manager_profile.pk,
                "fecha_hora_registro": "2026-12-01T10:00:00Z",
            },
            format="json",
        )

        self.assertEqual(link.status_code, status.HTTP_201_CREATED)
        self.assertEqual(foreign_link.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(visit.status_code, status.HTTP_201_CREATED)
        self.assertEqual(visit.data["registrada_por"], self.owner_profile.pk)
        self.assertEqual(foreign_visit.status_code, status.HTTP_403_FORBIDDEN)

    def test_resident_can_read_related_home_but_cannot_manage_its_links(self):
        self.client.force_authenticate(self.resident_account)

        homes = self.client.get("/api/viviendas/")
        forbidden_link = self.client.post(
            "/api/vinculos-vivienda/",
            {
                "persona": self.target_person.pk,
                "vivienda": self.home.pk,
                "rol": "conviviente",
            },
            format="json",
        )

        self.assertEqual(homes.status_code, status.HTTP_200_OK)
        self.assertEqual([home["id"] for home in homes.data], [self.home.pk])
        self.assertEqual(forbidden_link.status_code, status.HTTP_403_FORBIDDEN)

    def test_access_history_is_limited_to_own_attempts_or_managed_terrains(self):
        managed_point = PuntoAcceso.objects.create(
            terreno=self.terrain,
            vivienda=self.home,
            nombre="Entrada administrada",
            tipo="Peatonal",
            uso="Privado",
        )
        foreign_point = PuntoAcceso.objects.create(
            terreno=self.other_terrain,
            vivienda=self.other_home,
            nombre="Entrada ajena",
            tipo="Peatonal",
            uso="Privado",
        )
        resident_record = RegistroAcceso.objects.create(
            punto_acceso=managed_point,
            fecha_hora=timezone.now(),
            canal="app",
            resultado="permitido",
            persona=self.resident_profile.persona,
        )
        neighbor_record = RegistroAcceso.objects.create(
            punto_acceso=managed_point,
            fecha_hora=timezone.now(),
            canal="app",
            resultado="permitido",
            persona=self.target_person,
        )
        foreign_record = RegistroAcceso.objects.create(
            punto_acceso=foreign_point,
            fecha_hora=timezone.now(),
            canal="app",
            resultado="permitido",
            persona=self.target_person,
        )

        self.client.force_authenticate(self.resident_account)
        resident_history = self.client.get("/api/intentos-acceso/")
        self.assertEqual(
            {row["id"] for row in resident_history.data["results"]},
            {resident_record.pk},
        )

        self.client.force_authenticate(self.manager_account)
        manager_history = self.client.get("/api/intentos-acceso/")
        self.assertEqual(
            {row["id"] for row in manager_history.data["results"]},
            {resident_record.pk, neighbor_record.pk},
        )
        self.assertNotIn(
            foreign_record.pk,
            {row["id"] for row in manager_history.data["results"]},
        )


class JwtAuthenticationApiTests(APITestCase):
    def setUp(self):
        self.auth_user = get_user_model().objects.create_user(
            username="jwt-test-user",
            password="correct-test-password",
        )

    def test_api_requires_authentication_and_accepts_a_jwt_access_token(self):
        anonymous_response = self.client.get("/api/personas/")
        self.assertEqual(anonymous_response.status_code, status.HTTP_401_UNAUTHORIZED)

        token_response = self.client.post(
            "/api/token/",
            {
                "username": "jwt-test-user",
                "password": "correct-test-password",
            },
            format="json",
        )
        self.assertEqual(token_response.status_code, status.HTTP_200_OK)
        self.assertIn("access", token_response.data)
        self.assertIn("refresh", token_response.data)

        list_response = self.client.get(
            "/api/personas/",
            HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}",
        )
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data, [])

        create_response = self.client.post(
            "/api/personas/",
            {"nombre": "Ana", "apellido": "Pérez"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}",
        )
        self.assertEqual(create_response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertFalse(Persona.objects.filter(nombre="Ana", apellido="Pérez").exists())

        refresh_response = self.client.post(
            "/api/token/refresh/",
            {"refresh": token_response.data["refresh"]},
            format="json",
        )
        self.assertEqual(refresh_response.status_code, status.HTTP_200_OK)
        self.assertIn("access", refresh_response.data)

    def test_token_endpoint_rejects_invalid_credentials(self):
        response = self.client.post(
            "/api/token/",
            {"username": "jwt-test-user", "password": "incorrect"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)


class RegistroApiTests(APITestCase):
    registration_url = "/api/registro/"
    credentials = {
        "username": "ana-perez",
        "email": "ana@example.com",
        "password": "Unusual-Safe-Password-873!",
        "nombre": "Ana",
        "apellido": "Pérez",
    }

    def test_public_registration_creates_linked_user_and_can_sign_in(self):
        response = self.client.post(
            self.registration_url,
            self.credentials,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn("password", response.data)
        self.assertEqual(response.data["username"], self.credentials["username"])
        self.assertEqual(response.data["persona"]["nombre"], "Ana")

        user = get_user_model().objects.get(username=self.credentials["username"])
        self.assertTrue(user.check_password(self.credentials["password"]))
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)

        profile = Usuario.objects.get(cuenta=user)
        self.assertEqual(profile.persona.nombre, "Ana")
        self.assertEqual(profile.persona.apellido, "Pérez")

        token_response = self.client.post(
            "/api/token/",
            {
                "username": self.credentials["username"],
                "password": self.credentials["password"],
            },
            format="json",
        )
        self.assertEqual(token_response.status_code, status.HTTP_200_OK)

        protected_response = self.client.get(
            "/api/personas/",
            HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}",
        )
        self.assertEqual(protected_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(protected_response.data), 1)

    def test_registration_rejects_invalid_password_without_creating_records(self):
        response = self.client.post(
            self.registration_url,
            {**self.credentials, "password": "12345678"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)
        self.assertEqual(get_user_model().objects.count(), 0)
        self.assertEqual(Persona.objects.count(), 0)
        self.assertEqual(Usuario.objects.count(), 0)

    def test_registration_rejects_existing_username(self):
        get_user_model().objects.create_user(
            username=self.credentials["username"],
            password="Existing-Safe-Password-938!",
        )

        response = self.client.post(
            self.registration_url,
            self.credentials,
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("username", response.data)
        self.assertEqual(Persona.objects.count(), 0)
        self.assertEqual(Usuario.objects.count(), 0)


class UsuarioApiTests(AuthenticatedAPITestCase):
    list_url = "/api/usuarios/"
    credentials = {
        "username": "usuario-api",
        "email": "usuario@example.com",
        "password": "Strong-Password-839!",
        "nombre": "María",
        "apellido": "López",
    }

    def setUp(self):
        super().setUp()
        self.auth_user.is_staff = True
        self.auth_user.save(update_fields=("is_staff",))

    def create_usuario(self):
        response = self.client.post(
            self.list_url,
            self.credentials,
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response

    def test_usuario_crud_creates_linked_account_and_lists_and_retrieves_it(self):
        create_response = self.create_usuario()

        self.assertNotIn("password", create_response.data)
        self.assertEqual(create_response.data["username"], self.credentials["username"])
        self.assertEqual(create_response.data["persona"]["nombre"], "María")

        account = get_user_model().objects.get(username=self.credentials["username"])
        profile = Usuario.objects.get(cuenta=account)
        self.assertTrue(account.check_password(self.credentials["password"]))
        self.assertEqual(profile.persona.apellido, "López")

        list_response = self.client.get(self.list_url)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(list_response.data), 1)

        detail_url = f"{self.list_url}{profile.pk}/"
        detail_response = self.client.get(detail_url)
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.data["email"], self.credentials["email"])

    def test_usuario_update_changes_account_persona_and_password(self):
        create_response = self.create_usuario()
        account = get_user_model().objects.get(username=self.credentials["username"])
        detail_url = f"{self.list_url}{create_response.data['id']}/"

        response = self.client.patch(
            detail_url,
            {
                "username": "usuario-actualizado",
                "email": "nuevo@example.com",
                "nombre": "Mariana",
                "apellido": "García",
                "password": "Another-Strong-Password-294!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn("password", response.data)
        account.refresh_from_db()
        self.assertEqual(account.username, "usuario-actualizado")
        self.assertEqual(account.email, "nuevo@example.com")
        self.assertTrue(account.check_password("Another-Strong-Password-294!"))
        self.assertFalse(account.check_password(self.credentials["password"]))
        self.assertEqual(response.data["persona"]["nombre"], "Mariana")
        self.assertEqual(response.data["persona"]["apellido"], "García")

    def test_usuario_delete_removes_account_and_persona(self):
        create_response = self.create_usuario()
        account = get_user_model().objects.get(username=self.credentials["username"])
        persona_id = account.smartconnect_profile.persona_id

        response = self.client.delete(
            f"{self.list_url}{create_response.data['id']}/"
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(get_user_model().objects.filter(pk=account.pk).exists())
        self.assertFalse(Persona.objects.filter(pk=persona_id).exists())
        self.assertFalse(Usuario.objects.filter(pk=create_response.data["id"]).exists())

    def test_usuario_delete_with_related_persona_returns_conflict_without_deleting(self):
        create_response = self.create_usuario()
        account = get_user_model().objects.get(username=self.credentials["username"])
        persona = account.smartconnect_profile.persona
        Terreno.objects.create(nombre="Terreno de usuario", administrador=persona)

        response = self.client.delete(
            f"{self.list_url}{create_response.data['id']}/"
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertTrue(get_user_model().objects.filter(pk=account.pk).exists())
        self.assertTrue(Usuario.objects.filter(pk=create_response.data["id"]).exists())

    def test_usuario_crud_requires_staff_account(self):
        self.auth_user.is_staff = False
        self.auth_user.save(update_fields=("is_staff",))

        response = self.client.get(self.list_url)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)


class TerrenoViviendaPuntoAccesoModelTests(TestCase):
    def setUp(self):
        self.administrador = Persona.objects.create(
            nombre="Ana",
            apellido="Pérez",
        )
        self.terreno = Terreno.objects.create(
            nombre="Terreno Norte",
            administrador=self.administrador,
        )

    def test_terreno_cannot_be_deleted_while_it_has_viviendas_or_puntos_acceso(self):
        Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="Residencial",
        )
        PuntoAcceso.objects.create(
            terreno=self.terreno,
            nombre="Entrada",
            tipo="Peatonal",
            uso="Principal",
        )

        with self.assertRaises(ProtectedError):
            self.terreno.delete()

    def test_administrador_cannot_be_deleted_while_assigned_to_terreno(self):
        with self.assertRaises(ProtectedError):
            self.administrador.delete()

    def test_deleting_vivienda_keeps_punto_acceso_without_vivienda(self):
        vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="Residencial",
        )
        punto_acceso = PuntoAcceso.objects.create(
            terreno=self.terreno,
            vivienda=vivienda,
            nombre="Entrada",
            tipo="Peatonal",
            uso="Principal",
        )

        vivienda.delete()

        punto_acceso.refresh_from_db()
        self.assertIsNone(punto_acceso.vivienda)


class VinculoLaboralModelTests(TestCase):
    def setUp(self):
        self.administrador = Persona.objects.create(
            nombre="Ana",
            apellido="Pérez",
        )
        self.trabajador = Persona.objects.create(
            nombre="Luis",
            apellido="Gómez",
        )
        self.terreno = Terreno.objects.create(
            nombre="Terreno Norte",
            administrador=self.administrador,
        )

    def test_creates_active_labor_link_for_person_and_terrain(self):
        vinculo = VinculoLaboral.objects.create(
            persona=self.trabajador,
            terreno=self.terreno,
            funcion="Conserje",
        )

        self.assertTrue(vinculo.activo)
        self.assertEqual(self.trabajador.vinculos_laborales.get(), vinculo)
        self.assertEqual(self.terreno.vinculos_laborales.get(), vinculo)

    def test_person_and_terrain_cannot_be_deleted_while_labor_link_exists(self):
        VinculoLaboral.objects.create(
            persona=self.trabajador,
            terreno=self.terreno,
            funcion="Conserje",
        )

        with self.assertRaises(ProtectedError):
            self.trabajador.delete()
        with self.assertRaises(ProtectedError):
            self.terreno.delete()


class RemainingERModelTests(TestCase):
    def setUp(self):
        self.administrador = Persona.objects.create(
            nombre="Ana",
            apellido="Pérez",
        )
        self.trabajador = Persona.objects.create(
            nombre="Luis",
            apellido="Gómez",
        )
        self.terreno = Terreno.objects.create(
            nombre="Terreno Norte",
            administrador=self.administrador,
        )
        self.vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="Casa",
        )
        self.punto_acceso = PuntoAcceso.objects.create(
            terreno=self.terreno,
            vivienda=self.vivienda,
            nombre="Entrada",
            tipo="Peatonal",
            uso="Principal",
        )
        self.vinculo_laboral = VinculoLaboral.objects.create(
            persona=self.trabajador,
            terreno=self.terreno,
            funcion="Conserje",
        )
        self.auth_user = get_user_model().objects.create_user(username="ana")
        self.usuario = Usuario.objects.create(
            cuenta=self.auth_user,
            persona=self.administrador,
        )

    def test_usuario_links_django_account_to_unique_person(self):
        self.assertEqual(self.usuario.persona, self.administrador)
        self.assertEqual(self.auth_user.smartconnect_profile, self.usuario)
        self.assertEqual(self.administrador.usuario, self.usuario)

    def test_association_models_use_composite_primary_keys(self):
        vinculo_vivienda = VinculoVivienda.objects.create(
            persona=self.trabajador,
            vivienda=self.vivienda,
            rol="arrendatario",
        )
        permiso_punto = PermisoPunto.objects.create(
            vinculo_laboral=self.vinculo_laboral,
            punto_acceso=self.punto_acceso,
        )

        self.assertEqual(
            vinculo_vivienda.pk,
            (self.trabajador.pk, self.vivienda.pk),
        )
        self.assertEqual(
            permiso_punto.pk,
            (self.vinculo_laboral.pk, self.punto_acceso.pk),
        )

    def test_vinculo_vivienda_rejects_roles_outside_the_domain(self):
        with self.assertRaises(ValidationError):
            VinculoVivienda.objects.create(
                persona=self.trabajador,
                vivienda=self.vivienda,
                rol="otro",
            )

    def test_permiso_punto_requires_active_labor_link_in_same_terrain(self):
        otro_terreno = Terreno.objects.create(
            nombre="Terreno Sur",
            administrador=self.administrador,
        )
        otro_punto = PuntoAcceso.objects.create(
            terreno=otro_terreno,
            nombre="Entrada Sur",
            tipo="Peatonal",
            uso="Principal",
        )

        with self.assertRaises(ValidationError):
            PermisoPunto.objects.create(
                vinculo_laboral=self.vinculo_laboral,
                punto_acceso=otro_punto,
            )

        self.vinculo_laboral.activo = False
        self.vinculo_laboral.save(update_fields=("activo",))
        with self.assertRaises(ValidationError):
            PermisoPunto.objects.create(
                vinculo_laboral=self.vinculo_laboral,
                punto_acceso=self.punto_acceso,
            )

    def test_model_saves_reject_cross_terrain_housing_and_access_links(self):
        otro_terreno = Terreno.objects.create(
            nombre="Terreno Sur",
            administrador=self.administrador,
        )
        with self.assertRaises(ValidationError):
            PuntoAcceso.objects.create(
                terreno=otro_terreno,
                vivienda=self.vivienda,
                nombre="Entrada incorrecta",
                tipo="Peatonal",
                uso="Principal",
            )

        self.vivienda.terreno = otro_terreno
        with self.assertRaises(ValidationError):
            self.vivienda.save()

    def test_credential_uid_is_unique(self):
        CredencialRFID.objects.create(
            titular=self.trabajador,
            uid="rfid-001",
            estado="activa",
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CredencialRFID.objects.create(
                    titular=self.administrador,
                    uid="rfid-001",
                    estado="activa",
                )

    def test_visit_and_access_record_support_identified_and_unknown_attempts(self):
        now = timezone.now()
        visita = Visita.objects.create(
            visitante=self.trabajador,
            vivienda_destino=self.vivienda,
            registrada_por=self.usuario,
            fecha_hora_registro=now,
        )
        self.assertIsNone(visita.fecha_hora_salida)

        unknown_attempt = RegistroAcceso.objects.create(
            punto_acceso=self.punto_acceso,
            fecha_hora=now,
            canal="rfid",
            resultado="denegado",
            uid_recibido="rfid-desconocido",
            motivo_denegacion="Credencial no reconocida",
        )
        self.assertIsNone(unknown_attempt.persona)
        self.assertIsNone(unknown_attempt.credencial)
        self.assertIsNone(unknown_attempt.visita)
        self.assertIsNone(unknown_attempt.autorizado_por)

        credential = CredencialRFID.objects.create(
            titular=self.trabajador,
            uid="rfid-002",
            estado="activa",
        )
        identified_attempt = RegistroAcceso.objects.create(
            punto_acceso=self.punto_acceso,
            fecha_hora=now,
            canal="rfid",
            resultado="permitido",
            persona=self.trabajador,
            credencial=credential,
            visita=visita,
            autorizado_por=self.usuario,
        )
        self.assertEqual(identified_attempt.credencial, credential)
        self.assertEqual(identified_attempt.visita, visita)
        self.assertEqual(identified_attempt.autorizado_por, self.usuario)

    def test_access_record_requires_denial_reason_and_consistent_identity(self):
        now = timezone.now()
        with self.assertRaises(ValidationError):
            RegistroAcceso.objects.create(
                punto_acceso=self.punto_acceso,
                fecha_hora=now,
                canal="rfid",
                resultado="denegado",
            )

        credential = CredencialRFID.objects.create(
            titular=self.trabajador,
            uid="rfid-003",
            estado="activa",
        )
        with self.assertRaises(ValidationError):
            RegistroAcceso.objects.create(
                punto_acceso=self.punto_acceso,
                fecha_hora=now,
                canal="rfid",
                resultado="permitido",
                persona=self.administrador,
                credencial=credential,
            )

        visita = Visita.objects.create(
            visitante=self.trabajador,
            vivienda_destino=self.vivienda,
            registrada_por=self.usuario,
            fecha_hora_registro=now,
        )
        with self.assertRaises(ValidationError):
            RegistroAcceso.objects.create(
                punto_acceso=self.punto_acceso,
                fecha_hora=now,
                canal="app",
                resultado="permitido",
                persona=self.administrador,
                visita=visita,
            )

        otro_terreno = Terreno.objects.create(
            nombre="Terreno Sur",
            administrador=self.administrador,
        )
        vivienda_destino = Vivienda.objects.create(
            terreno=otro_terreno,
            identificador="Casa 2",
            tipo="Casa",
        )
        visita_otro_terreno = Visita.objects.create(
            visitante=self.trabajador,
            vivienda_destino=vivienda_destino,
            registrada_por=self.usuario,
            fecha_hora_registro=now,
        )
        with self.assertRaises(ValidationError):
            RegistroAcceso.objects.create(
                punto_acceso=self.punto_acceso,
                fecha_hora=now,
                canal="app",
                resultado="permitido",
                persona=self.trabajador,
                visita=visita_otro_terreno,
            )


@override_settings(DEBUG=True)
class SeedDemoCommandTests(TestCase):
    def test_seed_demo_is_repeatable_and_creates_expected_scenarios(self):
        output = StringIO()
        call_command("seed_demo", stdout=output)
        call_command("seed_demo", stdout=output)

        self.assertEqual(
            Persona.objects.filter(nombre__startswith="Demo ").count(),
            100,
        )
        self.assertEqual(
            Terreno.objects.filter(nombre__startswith="Terreno demo ").count(),
            100,
        )
        self.assertEqual(
            Vivienda.objects.filter(
                identificador__startswith="Vivienda demo ",
            ).count(),
            100,
        )
        self.assertEqual(
            PuntoAcceso.objects.filter(nombre__startswith="Acceso demo ").count(),
            100,
        )
        self.assertEqual(
            Usuario.objects.filter(cuenta__username__startswith="demo_").count(),
            4,
        )
        self.assertEqual(RegistroAcceso.objects.count(), 14)

        resident = Persona.objects.get(
            nombre="Demo Residente",
            apellido="Autorizado",
        )
        worker = Persona.objects.get(
            nombre="Demo Trabajador",
            apellido="Autorizado",
        )
        first_home = Vivienda.objects.get(identificador="Vivienda demo 001")
        first_point = PuntoAcceso.objects.get(nombre="Acceso demo 001")
        self.assertTrue(
            VinculoVivienda.objects.filter(
                persona=resident,
                vivienda=first_home,
            ).exists()
        )
        self.assertTrue(
            PermisoPunto.objects.filter(
                vinculo_laboral__persona=worker,
                punto_acceso=first_point,
                vinculo_laboral__activo=True,
            ).exists()
        )
        resident_attempts = RegistroAcceso.objects.filter(persona=resident)
        self.assertEqual(resident_attempts.count(), 12)
        self.assertEqual(
            resident_attempts.filter(
                resultado=RegistroAccesoResultado.PERMITIDO
            ).count(),
            8,
        )
        self.assertEqual(
            resident_attempts.filter(
                resultado=RegistroAccesoResultado.DENEGADO
            ).count(),
            4,
        )

        client = APIClient()
        resident_account = get_user_model().objects.get(
            username="demo_residente_autorizado"
        )
        client.force_authenticate(user=resident_account)
        first_page = client.get("/api/intentos-acceso/")
        second_page = client.get("/api/intentos-acceso/", {"page": 2})
        denied_page = client.get(
            "/api/intentos-acceso/",
            {"resultado": RegistroAccesoResultado.DENEGADO},
        )
        self.assertEqual(first_page.data["count"], 12)
        self.assertEqual(len(first_page.data["results"]), 10)
        self.assertEqual(len(second_page.data["results"]), 2)
        self.assertEqual(denied_page.data["count"], 4)

        no_permission_account = get_user_model().objects.get(
            username="demo_residente_sin_permiso"
        )
        client.force_authenticate(user=no_permission_account)
        own_history = client.get("/api/intentos-acceso/")
        other_person_history = client.get(
            "/api/intentos-acceso/",
            {"persona": resident.pk},
        )
        self.assertEqual(own_history.data["count"], 1)
        self.assertEqual(other_person_history.data["count"], 0)

        manager_account = get_user_model().objects.get(
            username="demo_admin_terreno"
        )
        client.force_authenticate(user=manager_account)
        managed_history = client.get("/api/intentos-acceso/")
        self.assertEqual(managed_history.data["count"], 14)

        worker_account = get_user_model().objects.get(username="demo_trabajador")
        client.force_authenticate(user=worker_account)
        worker_history = client.get("/api/intentos-acceso/")
        self.assertEqual(worker_history.data["count"], 1)
        self.assertEqual(
            worker_history.data["results"][0]["resultado"],
            RegistroAccesoResultado.PERMITIDO,
        )

        self.assertTrue(worker_account.check_password("DemoSmartConnect2026!"))
        self.assertIn("Semillas listas", output.getvalue())
