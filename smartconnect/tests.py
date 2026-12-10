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
    CambioDuracionInvitacion,
    CredencialRFID,
    DispositivoAcceso,
    Invitacion,
    Persona,
    PermisoPunto,
    PuntoAcceso,
    RegistroAcceso,
    RegistroAccesoResultado,
    Terreno,
    Usuario,
    VinculoLaboral,
    VinculoVivienda,
    Vivienda,
)


class ApiRootTests(TestCase):
    def test_api_root_requires_authentication(self):
        response = self.client.get("/api/", HTTP_ACCEPT="text/html")

        self.assertEqual(response.status_code, 401)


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
            tipo="casa",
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
                "tipo": "casa",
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
        self.assertEqual(list_response.data["count"], 1)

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
        self.assertEqual(list_response.data["count"], 1)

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
            {"estado": "bloqueada"},
            format="json",
        )
        self.assertEqual(update_response.status_code, status.HTTP_200_OK)
        self.assertEqual(update_response.data["estado"], "bloqueada")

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
            tipo="casa",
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
        self.assertEqual(list_response.data["count"], 1)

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
            tipo="casa",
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
        self.assertEqual(list_response.data["count"], 1)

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


class RegistroAccesoApiTests(AuthenticatedAPITestCase):
    list_url = "/api/registros-acceso/"

    def setUp(self):
        super().setUp()
        self.residente = Persona.objects.create(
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
            tipo="casa",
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
            titular=self.residente,
            uid="RFID-RESIDENTE",
            estado="activa",
        )
        self.usuario = Usuario.objects.create(
            cuenta=self.auth_user,
            persona=self.administrador,
        )
        VinculoVivienda.objects.create(
            persona=self.residente,
            vivienda=self.vivienda,
            rol="arrendatario",
        )

    def request_access(self, uid=None):
        return APIClient().post(
            "/api/accesos/uid/",
            {"acceso": self.punto_acceso.pk, "uid": uid or self.credencial.uid},
            format="json",
            HTTP_X_DEVICE_ID=str(self.device.pk),
            HTTP_X_DEVICE_KEY=self.device_key,
        )

    def test_create_list_and_retrieve_registro_acceso(self):
        create_response = self.request_access()

        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        registro_id = create_response.data["id"]
        self.assertEqual(create_response.data["resultado"], "permitido")
        self.assertEqual(create_response.data["credencial"], self.credencial.pk)
        self.assertEqual(create_response.data["dispositivo"], self.device.pk)
        self.assertEqual(create_response.data["persona"], self.residente.pk)

        list_response = self.client.get(self.list_url)
        self.assertEqual(list_response.status_code, status.HTTP_200_OK)
        self.assertEqual(list_response.data["count"], 1)

        detail_response = self.client.get(f"{self.list_url}{registro_id}/")
        self.assertEqual(detail_response.status_code, status.HTTP_200_OK)
        self.assertEqual(detail_response.data["punto_acceso"], self.punto_acceso.pk)
        self.assertEqual(detail_response.data["dispositivo"], self.device.pk)
        self.assertEqual(detail_response.data["medio"], "uid")

    def test_access_history_is_read_only_through_the_api(self):
        record = self.request_access()
        detail_url = f"{self.list_url}{record.data['id']}/"

        update_response = self.client.patch(
            detail_url,
            {"resultado": "denegado", "motivo": "Cambio"},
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
                "medio": "uid",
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


class AccesoTestMixin:
    """Terreno con dos viviendas, puntos privados, un punto común y otro terreno."""

    def crear_escenario(self):
        self.persona = Persona.objects.create(nombre="Eva", apellido="Rojas")
        self.administrador = Persona.objects.create(nombre="Ana", apellido="Pérez")
        self.terreno = Terreno.objects.create(
            nombre="Conjunto Central",
            administrador=self.administrador,
        )
        self.otra_terreno = Terreno.objects.create(
            nombre="Conjunto Sur",
            administrador=self.administrador,
        )
        self.vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="casa",
        )
        self.otra_vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 2",
            tipo="casa",
        )
        self.vivienda_sur = Vivienda.objects.create(
            terreno=self.otra_terreno,
            identificador="Casa 3",
            tipo="casa",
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
            rol="arrendatario",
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


class AccesoUIDApiTests(AccesoTestMixin, APITestCase):
    url = "/api/accesos/uid/"

    def setUp(self):
        self.crear_escenario()

    def request_uid(self, point, uid, reader_point=None, **extra):
        reader, key = self.readers[(reader_point or point).pk]
        headers = {"HTTP_X_DEVICE_ID": str(reader.pk), "HTTP_X_DEVICE_KEY": key}
        headers.update(extra)
        return self.client.post(
            self.url,
            {"acceso": point.pk, "uid": uid},
            format="json",
            **headers,
        )

    def test_uid_grants_home_and_common_access_but_denies_other_points(self):
        for point, expected_result in (
            (self.punto_vivienda, "permitido"),
            (self.punto_comun, "permitido"),
            (self.punto_otra_vivienda, "denegado"),
            (self.punto_sur, "denegado"),
        ):
            with self.subTest(point=point.nombre):
                response = self.request_uid(point, self.credencial.uid)

                self.assertEqual(response.status_code, status.HTTP_201_CREATED)
                self.assertEqual(response.data["resultado"], expected_result)
                self.assertEqual(response.data["medio"], "uid")
                self.assertEqual(response.data["persona"], self.persona.pk)
                self.assertEqual(response.data["credencial"], self.credencial.pk)
                self.assertTrue(response.data["motivo"])
        self.assertEqual(
            RegistroAcceso.objects.filter(medio="uid").count(),
            4,
        )

    def test_unknown_and_blocked_uid_attempts_are_logged_as_denied(self):
        unknown = self.request_uid(self.punto_vivienda, "TAG-DESCONOCIDO")
        self.credencial.estado = "bloqueada"
        self.credencial.save(update_fields=("estado",))
        blocked = self.request_uid(self.punto_vivienda, self.credencial.uid)

        for response, expected_person in (
            (unknown, None),
            (blocked, self.persona.pk),
        ):
            self.assertEqual(response.status_code, status.HTTP_201_CREATED)
            self.assertEqual(response.data["resultado"], "denegado")
            self.assertEqual(response.data["persona"], expected_person)
            self.assertTrue(response.data["motivo"])
        self.assertEqual(unknown.data["uid_recibido"], "TAG-DESCONOCIDO")
        self.assertIn("bloqueada", blocked.data["motivo"])
        self.assertEqual(RegistroAcceso.objects.count(), 2)

    def test_uid_requires_valid_reader_and_matching_access(self):
        reader, key = self.readers[self.punto_vivienda.pk]
        payload = {"acceso": self.punto_vivienda.pk, "uid": self.credencial.uid}

        missing_key = self.client.post(self.url, payload, format="json")
        wrong_key = self.client.post(
            self.url,
            payload,
            format="json",
            HTTP_X_DEVICE_ID=str(reader.pk),
            HTTP_X_DEVICE_KEY="incorrect",
        )
        wrong_point = self.request_uid(
            self.punto_comun,
            self.credencial.uid,
            reader_point=self.punto_vivienda,
        )
        missing_point = self.client.post(
            self.url,
            {"acceso": 999999, "uid": self.credencial.uid},
            format="json",
            HTTP_X_DEVICE_ID=str(reader.pk),
            HTTP_X_DEVICE_KEY=key,
        )
        invalid_body = self.client.post(
            self.url,
            {"acceso": self.punto_vivienda.pk},
            format="json",
            HTTP_X_DEVICE_ID=str(reader.pk),
            HTTP_X_DEVICE_KEY=key,
        )
        reader.activo = False
        reader.save(update_fields=("activo",))
        inactive_reader = self.request_uid(self.punto_vivienda, self.credencial.uid)

        self.assertEqual(missing_key.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(wrong_key.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(wrong_point.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(missing_point.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(invalid_body.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(inactive_reader.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(RegistroAcceso.objects.count(), 0)

    def test_resident_jwt_cannot_impersonate_another_holder_through_uid(self):
        other = Persona.objects.create(nombre="Otro", apellido="Titular")
        CredencialRFID.objects.create(titular=other, uid="TAG-OTRO", estado="activa")
        account = get_user_model().objects.create_user(
            username="residente-jwt",
            password="test-password",
        )
        Usuario.objects.create(cuenta=account, persona=self.persona)
        token = self.client.post(
            "/api/token/",
            {"username": "residente-jwt", "password": "test-password"},
            format="json",
        ).data["access"]

        response = self.client.post(
            self.url,
            {"acceso": self.punto_vivienda.pk, "uid": "TAG-OTRO"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(RegistroAcceso.objects.count(), 0)

    def test_worker_without_home_is_authorized_only_while_active(self):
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
        worker_response = self.request_uid(self.punto_otra_vivienda, credential.uid)
        employment.activo = False
        employment.save(update_fields=("activo",))
        inactive_response = self.request_uid(self.punto_otra_vivienda, credential.uid)

        self.assertEqual(worker_response.data["resultado"], "permitido")
        self.assertIn("Trabajador", worker_response.data["motivo"])
        self.assertEqual(inactive_response.data["resultado"], "denegado")

    def test_disabled_access_is_logged_as_denied_attempt(self):
        self.punto_vivienda.activo = False
        self.punto_vivienda.save(update_fields=("activo",))

        response = self.request_uid(self.punto_vivienda, self.credencial.uid)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["resultado"], "denegado")
        self.assertIn("deshabilitado", response.data["motivo"])
        self.assertEqual(RegistroAcceso.objects.count(), 1)


class AccesoMovilApiTests(AccesoTestMixin, AuthenticatedAPITestCase):
    url = "/api/accesos/movil/"

    def setUp(self):
        super().setUp()
        self.crear_escenario()
        self.profile = Usuario.objects.create(
            cuenta=self.auth_user,
            persona=self.persona,
        )

    def test_movil_uses_jwt_person_and_records_both_decisions(self):
        allowed = self.client.post(
            self.url,
            {"acceso": self.punto_vivienda.pk},
            format="json",
        )
        denied = self.client.post(
            self.url,
            {"acceso": self.punto_otra_vivienda.pk},
            format="json",
        )

        self.assertEqual(allowed.status_code, status.HTTP_201_CREATED)
        self.assertEqual(allowed.data["persona"], self.persona.pk)
        self.assertEqual(allowed.data["punto_acceso"], self.punto_vivienda.pk)
        self.assertEqual(allowed.data["medio"], "movil")
        self.assertEqual(allowed.data["resultado"], "permitido")
        self.assertTrue(allowed.data["motivo"])
        self.assertIsNotNone(allowed.data["fecha_hora"])
        self.assertEqual(denied.status_code, status.HTTP_201_CREATED)
        self.assertEqual(denied.data["resultado"], "denegado")
        self.assertTrue(denied.data["motivo"])
        self.assertEqual(RegistroAcceso.objects.count(), 2)

    def test_movil_simulated_proximity_can_deny_the_attempt(self):
        response = self.client.post(
            self.url,
            {"acceso": self.punto_vivienda.pk, "proximidad_confirmada": False},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["resultado"], "denegado")
        self.assertIn("rango", response.data["motivo"])

    def test_movil_validates_authentication_body_and_client_controlled_fields(self):
        payload = {"acceso": self.punto_vivienda.pk}
        anonymous = APIClient().post(self.url, payload, format="json")
        missing_field = self.client.post(self.url, {}, format="json")
        forged_decision = self.client.post(
            self.url,
            {**payload, "persona": self.administrador.pk, "resultado": "permitido"},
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
        self.assertEqual(RegistroAcceso.objects.count(), 0)

        self.profile.delete()
        unlinked = self.client.post(self.url, payload, format="json")
        self.assertEqual(unlinked.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(RegistroAcceso.objects.count(), 0)

    def test_disabled_access_is_logged_as_denied_attempt(self):
        self.punto_vivienda.activo = False
        self.punto_vivienda.save(update_fields=("activo",))

        response = self.client.post(
            self.url,
            {"acceso": self.punto_vivienda.pk},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["resultado"], "denegado")
        self.assertIn("deshabilitado", response.data["motivo"])


class HistorialAccesoApiTests(AccesoTestMixin, AuthenticatedAPITestCase):
    url = "/api/registros-acceso/"

    def setUp(self):
        super().setUp()
        self.crear_escenario()
        self.now = timezone.now()
        self.records = []
        for number in range(12):
            denied = number % 2 == 0
            self.records.append(
                RegistroAcceso.objects.create(
                    punto_acceso=self.punto_vivienda,
                    fecha_hora=self.now - timedelta(minutes=number),
                    medio="movil",
                    resultado="denegado" if denied else "permitido",
                    persona=self.persona,
                    motivo="Sin permiso" if denied else "Autorizado",
                )
            )

    def test_history_paginates_in_reverse_chronological_order_by_default(self):
        first_page = self.client.get(self.url)
        second_page = self.client.get(self.url, {"page": 2})
        custom_size = self.client.get(self.url, {"page_size": 5})

        self.assertEqual(first_page.status_code, status.HTTP_200_OK)
        self.assertEqual(first_page.data["count"], 12)
        self.assertEqual(len(first_page.data["results"]), 10)
        self.assertEqual(first_page.data["results"][0]["id"], self.records[0].pk)
        self.assertIsNotNone(first_page.data["next"])
        self.assertEqual(len(second_page.data["results"]), 2)
        self.assertEqual(len(custom_size.data["results"]), 5)

    def test_history_ordering_can_switch_between_ascending_and_descending(self):
        ascending = self.client.get(self.url, {"ordering": "fecha_hora"})
        descending = self.client.get(self.url, {"ordering": "-fecha_hora"})

        self.assertEqual(ascending.data["results"][0]["id"], self.records[-1].pk)
        self.assertEqual(descending.data["results"][0]["id"], self.records[0].pk)

    def test_history_filters_can_be_combined(self):
        denied_results = self.client.get(self.url, {"resultado": "denegado"})
        combined_filters = self.client.get(
            self.url,
            {
                "persona": self.persona.pk,
                "terreno": self.terreno.pk,
                "acceso": self.punto_vivienda.pk,
                "medio": "movil",
                "resultado": "denegado",
                "desde": (self.now - timedelta(hours=1)).isoformat(),
                "hasta": self.now.isoformat(),
            },
        )
        invalid_date = self.client.get(self.url, {"desde": "no-es-una-fecha"})

        self.assertEqual(denied_results.data["count"], 6)
        self.assertTrue(
            all(item["resultado"] == "denegado" for item in denied_results.data["results"])
        )
        self.assertEqual(combined_filters.data["count"], 6)
        self.assertEqual(invalid_date.status_code, status.HTTP_400_BAD_REQUEST)


class ListadosPaginadosApiTests(AuthenticatedAPITestCase):
    def test_master_lists_are_paginated_and_sortable(self):
        admin = Persona.objects.create(nombre="Administrador", apellido="General")
        for number in range(12):
            Terreno.objects.create(nombre=f"Terreno {number:02d}", administrador=admin)

        first_page = self.client.get("/api/terrenos/")
        second_page = self.client.get("/api/terrenos/", {"page": 2})
        by_name_desc = self.client.get("/api/terrenos/", {"ordering": "-nombre"})
        invalid_field = self.client.get("/api/terrenos/", {"ordering": "inexistente"})

        self.assertEqual(first_page.status_code, status.HTTP_200_OK)
        self.assertEqual(first_page.data["count"], 12)
        self.assertEqual(len(first_page.data["results"]), 10)
        self.assertEqual(len(second_page.data["results"]), 2)
        self.assertEqual(by_name_desc.data["results"][0]["nombre"], "Terreno 11")
        self.assertEqual(invalid_field.data["results"][0]["nombre"], "Terreno 00")

    def test_validations_reject_short_names_and_unknown_states(self):
        admin = Persona.objects.create(nombre="Administrador", apellido="General")
        short_name = self.client.post(
            "/api/personas/",
            {"nombre": "Al", "apellido": "Pérez"},
            format="json",
        )
        bad_state = self.client.post(
            "/api/credenciales-rfid/",
            {"titular": admin.pk, "uid": "TAG-NUEVO", "estado": "perdida"},
            format="json",
        )
        terreno = Terreno.objects.create(nombre="Terreno Norte", administrador=admin)
        bad_home_type = self.client.post(
            "/api/viviendas/",
            {"terreno": terreno.pk, "identificador": "Casa 9", "tipo": "bodega"},
            format="json",
        )

        self.assertEqual(short_name.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("nombre", short_name.data)
        self.assertEqual(bad_state.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("estado", bad_state.data)
        self.assertEqual(bad_home_type.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("tipo", bad_home_type.data)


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
            tipo="casa",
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
            tipo="casa",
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
            {home["id"] for home in homes.data["results"]},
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

    def test_home_administrator_can_manage_only_their_home_links(self):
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
        self.assertEqual(link.status_code, status.HTTP_201_CREATED)
        self.assertEqual(foreign_link.status_code, status.HTTP_403_FORBIDDEN)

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
        self.assertEqual([home["id"] for home in homes.data["results"]], [self.home.pk])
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
            medio="movil",
            resultado="permitido",
            motivo="Acceso autorizado.",
            persona=self.resident_profile.persona,
        )
        neighbor_record = RegistroAcceso.objects.create(
            punto_acceso=managed_point,
            fecha_hora=timezone.now(),
            medio="movil",
            resultado="permitido",
            motivo="Acceso autorizado.",
            persona=self.target_person,
        )
        foreign_record = RegistroAcceso.objects.create(
            punto_acceso=foreign_point,
            fecha_hora=timezone.now(),
            medio="movil",
            resultado="permitido",
            motivo="Acceso autorizado.",
            persona=self.target_person,
        )

        self.client.force_authenticate(self.resident_account)
        resident_history = self.client.get("/api/registros-acceso/")
        self.assertEqual(
            {row["id"] for row in resident_history.data["results"]},
            {resident_record.pk},
        )

        self.client.force_authenticate(self.manager_account)
        manager_history = self.client.get("/api/registros-acceso/")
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
        self.assertEqual(list_response.data["results"], [])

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
        self.assertEqual(protected_response.data["count"], 1)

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
        self.assertEqual(list_response.data["count"], 1)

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
            tipo="casa",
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
            tipo="casa",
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
            tipo="casa",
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

    def test_access_record_supports_identified_and_unknown_attempts(self):
        now = timezone.now()
        unknown_attempt = RegistroAcceso.objects.create(
            punto_acceso=self.punto_acceso,
            fecha_hora=now,
            medio="uid",
            resultado="denegado",
            uid_recibido="rfid-desconocido",
            motivo="Credencial no reconocida",
        )
        self.assertIsNone(unknown_attempt.persona)
        self.assertIsNone(unknown_attempt.credencial)

        credential = CredencialRFID.objects.create(
            titular=self.trabajador,
            uid="rfid-002",
            estado="activa",
        )
        identified_attempt = RegistroAcceso.objects.create(
            punto_acceso=self.punto_acceso,
            fecha_hora=now,
            medio="uid",
            resultado="permitido",
            motivo="Acceso autorizado.",
            persona=self.trabajador,
            credencial=credential,
        )
        self.assertEqual(identified_attempt.credencial, credential)

    def test_access_record_requires_denial_reason_and_consistent_identity(self):
        now = timezone.now()
        with self.assertRaises(ValidationError):
            RegistroAcceso.objects.create(
                punto_acceso=self.punto_acceso,
                fecha_hora=now,
                medio="uid",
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
                medio="uid",
                resultado="permitido",
                motivo="Acceso autorizado.",
                persona=self.administrador,
                credencial=credential,
            )




class InvitacionModelTests(TestCase):
    def setUp(self):
        self.admin = Persona.objects.create(nombre="Ana", apellido="Pérez")
        self.owner = Persona.objects.create(nombre="Dueño", apellido="Casa")
        self.terreno = Terreno.objects.create(
            nombre="Terreno Norte",
            administrador=self.admin,
        )
        self.otro_terreno = Terreno.objects.create(
            nombre="Terreno Sur",
            administrador=self.admin,
        )
        self.acceso = PuntoAcceso.objects.create(
            terreno=self.terreno,
            nombre="Portón principal",
            tipo="Vehicular",
            uso="Común",
        )
        self.emitida = timezone.now()

    def crear_invitacion(self, **overrides):
        data = {
            "solicitante": self.owner,
            "nombre_invitado": "Camila Soto",
            "acceso": self.acceso,
            "codigo_qr": "codigo-aleatorio-largo",
            "emitida_en": self.emitida,
            "duracion_minutos": self.terreno.duracion_invitacion_minutos,
            "vence_en": Invitacion.calcular_vencimiento(
                self.emitida,
                self.terreno.duracion_invitacion_minutos,
            ),
        }
        data.update(overrides)
        return Invitacion.objects.create(**data)

    def test_terrain_default_duration_is_30_minutes_and_must_be_positive(self):
        self.assertEqual(self.terreno.duracion_invitacion_minutos, 30)
        for invalid in (0, 1441):
            self.terreno.duracion_invitacion_minutos = invalid
            with self.subTest(duracion=invalid):
                with self.assertRaises(ValidationError):
                    self.terreno.full_clean()

    def test_invitation_expires_at_issue_plus_duration_and_is_single_use(self):
        invitation = self.crear_invitacion()

        self.assertEqual(invitation.vence_en, self.emitida + timedelta(minutes=30))
        self.assertEqual(invitation.estado, "vigente")
        self.assertTrue(invitation.esta_vigente(self.emitida + timedelta(minutes=29)))
        self.assertFalse(invitation.esta_vigente(self.emitida + timedelta(minutes=30)))

        with self.assertRaises(ValidationError):
            self.crear_invitacion(codigo_qr="otro", vence_en=self.emitida)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Invitacion.objects.bulk_create(
                    [
                        Invitacion(
                            solicitante=self.owner,
                            nombre_invitado="Otra Persona",
                            acceso=self.acceso,
                            codigo_qr="codigo-aleatorio-largo",
                            emitida_en=self.emitida,
                            duracion_minutos=30,
                            vence_en=self.emitida + timedelta(minutes=30),
                        )
                    ]
                )

    def test_adjusting_duration_keeps_issue_time(self):
        invitation = self.crear_invitacion()

        invitation.duracion_minutos = 45
        invitation.vence_en = Invitacion.calcular_vencimiento(invitation.emitida_en, 45)
        invitation.save()

        invitation.refresh_from_db()
        self.assertEqual(invitation.emitida_en, self.emitida)
        self.assertEqual(invitation.vence_en, self.emitida + timedelta(minutes=45))

    def test_invitation_validates_name_duration_and_final_states(self):
        for overrides in (
            {"nombre_invitado": "Al"},
            {"duracion_minutos": 0, "vence_en": self.emitida},
            {"estado": "utilizada"},
            {"estado": "revocada"},
            {"estado": "vencida"},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(ValidationError):
                    self.crear_invitacion(codigo_qr=str(overrides), **overrides)

        used = self.crear_invitacion(
            codigo_qr="usada",
            estado="utilizada",
            utilizada_en=self.emitida,
        )
        revoked = self.crear_invitacion(
            codigo_qr="revocada",
            estado="revocada",
            revocada_en=self.emitida,
            revocada_por=self.admin,
        )
        self.assertFalse(used.esta_vigente(self.emitida))
        self.assertFalse(revoked.esta_vigente(self.emitida))

    def test_duration_changes_are_audited_with_coherent_scope(self):
        invitation = self.crear_invitacion()
        default_change = CambioDuracionInvitacion.objects.create(
            alcance="predeterminado",
            terreno=self.terreno,
            cambiado_por=self.admin,
            fecha_hora=self.emitida,
            valor_anterior=30,
            valor_nuevo=60,
        )
        invitation_change = CambioDuracionInvitacion.objects.create(
            alcance="invitacion",
            terreno=self.terreno,
            invitacion=invitation,
            cambiado_por=self.admin,
            fecha_hora=self.emitida,
            valor_anterior=30,
            valor_nuevo=45,
        )
        self.assertEqual(default_change.valor_nuevo, 60)
        self.assertEqual(invitation_change.invitacion, invitation)

        with self.assertRaises(ValidationError):
            CambioDuracionInvitacion.objects.create(
                alcance="invitacion",
                terreno=self.otro_terreno,
                invitacion=invitation,
                cambiado_por=self.admin,
                fecha_hora=self.emitida,
                valor_anterior=30,
                valor_nuevo=45,
            )
        with self.assertRaises(ValidationError):
            CambioDuracionInvitacion.objects.create(
                alcance="predeterminado",
                terreno=self.terreno,
                cambiado_por=self.admin,
                fecha_hora=self.emitida,
                valor_anterior=30,
                valor_nuevo=0,
            )
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                CambioDuracionInvitacion.objects.bulk_create(
                    [
                        CambioDuracionInvitacion(
                            alcance="predeterminado",
                            terreno=self.terreno,
                            invitacion=invitation,
                            cambiado_por=self.admin,
                            fecha_hora=self.emitida,
                            valor_anterior=30,
                            valor_nuevo=45,
                        )
                    ]
                )

    def test_qr_attempt_records_invitation_without_person_or_code(self):
        invitation = self.crear_invitacion()
        record = RegistroAcceso.objects.create(
            punto_acceso=self.acceso,
            fecha_hora=self.emitida,
            medio="qr",
            resultado="permitido",
            motivo="Invitación vigente",
            invitacion=invitation,
        )
        unknown = RegistroAcceso.objects.create(
            punto_acceso=self.acceso,
            fecha_hora=self.emitida,
            medio="qr",
            resultado="denegado",
            motivo="Código desconocido",
        )

        self.assertEqual(record.invitacion.solicitante, self.owner)
        self.assertEqual(record.invitacion.nombre_invitado, "Camila Soto")
        self.assertIsNone(unknown.persona)
        self.assertNotIn("codigo", [field.name for field in RegistroAcceso._meta.fields])

        with self.assertRaises(ValidationError):
            RegistroAcceso.objects.create(
                punto_acceso=self.acceso,
                fecha_hora=self.emitida,
                medio="qr",
                resultado="permitido",
                motivo="Invitación vigente",
                persona=self.owner,
                invitacion=invitation,
            )
        with self.assertRaises(ValidationError):
            RegistroAcceso.objects.create(
                punto_acceso=self.acceso,
                fecha_hora=self.emitida,
                medio="movil",
                resultado="permitido",
                motivo="Acceso autorizado.",
                persona=self.owner,
                invitacion=invitation,
            )

    def test_database_rejects_states_types_and_profiles_outside_the_domain(self):
        vivienda = Vivienda.objects.create(
            terreno=self.terreno,
            identificador="Casa 1",
            tipo="casa",
        )
        credential = CredencialRFID.objects.create(titular=self.owner, uid="TAG-1")
        link = VinculoLaboral.objects.create(
            persona=self.owner,
            terreno=self.terreno,
            funcion="Guardia",
        )
        for queryset, field, value in (
            (CredencialRFID.objects.filter(pk=credential.pk), "estado", "perdida"),
            (Vivienda.objects.filter(pk=vivienda.pk), "tipo", "bodega"),
            (VinculoLaboral.objects.filter(pk=link.pk), "perfil", "jefe"),
        ):
            with self.subTest(field=field):
                with self.assertRaises(IntegrityError):
                    with transaction.atomic():
                        queryset.update(**{field: value})

    def test_labor_link_profile_distinguishes_operator(self):
        link = VinculoLaboral.objects.create(
            persona=self.owner,
            terreno=self.terreno,
            funcion="Guardia",
            perfil="operador",
        )
        self.assertEqual(link.perfil, "operador")
        self.assertEqual(
            VinculoLaboral.objects.create(
                persona=self.admin,
                terreno=self.terreno,
                funcion="Jardinero",
            ).perfil,
            "trabajador",
        )


@override_settings(DEBUG=True)
class SeedDemoCommandTests(TestCase):
    def test_seed_demo_is_repeatable_and_creates_expected_scenarios(self):
        output = StringIO()
        call_command("seed_demo", stdout=output)
        call_command("seed_demo", stdout=output)

        self.assertEqual(
            Persona.objects.filter(nombre__startswith="Demo ").count(),
            101,  # 100 personas base + el operador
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
            6,
        )
        # 18 móvil + 4 UID + 4 QR, sin duplicar al ejecutar dos veces.
        self.assertEqual(RegistroAcceso.objects.count(), 26)
        self.assertEqual(RegistroAcceso.objects.filter(medio="uid").count(), 4)
        self.assertEqual(RegistroAcceso.objects.filter(medio="qr").count(), 4)
        self.assertEqual(CredencialRFID.objects.count(), 4)
        self.assertEqual(DispositivoAcceso.objects.count(), 2)

        # Invitaciones del propietario administrador en cada estado.
        ahora = timezone.now()
        invitaciones = {i.nombre_invitado: i for i in Invitacion.objects.all()}
        self.assertEqual(len(invitaciones), 4)
        self.assertTrue(invitaciones["Invitado Vigente Demo"].esta_vigente(ahora))
        self.assertEqual(invitaciones["Invitado Utilizado Demo"].estado, "utilizada")
        self.assertEqual(invitaciones["Invitado Revocado Demo"].estado, "revocada")
        self.assertTrue(invitaciones["Invitado Vencido Demo"].esta_vencida(ahora))
        self.assertEqual(CambioDuracionInvitacion.objects.count(), 1)
        self.assertIn(invitaciones["Invitado Vigente Demo"].codigo_qr, output.getvalue())

        first_terrain = Terreno.objects.get(nombre="Terreno demo 001")
        self.assertEqual(
            PuntoAcceso.objects.filter(
                terreno=first_terrain,
                vivienda__isnull=True,
            ).count(),
            2,
        )
        owner = Persona.objects.get(nombre="Demo Propietario")
        self.assertTrue(
            VinculoVivienda.objects.filter(
                persona=owner,
                rol="propietario_administrador",
            ).exists()
        )
        # Las cuentas de escenarios no administran terrenos ajenos al escenario.
        self.assertEqual(
            Terreno.objects.filter(
                administrador__usuario__cuenta__username__startswith="demo_"
            ).count(),
            1,
        )

        def client_for(username):
            client = APIClient()
            client.force_authenticate(
                user=get_user_model().objects.get(username=username)
            )
            return client

        door = PuntoAcceso.objects.get(nombre="Acceso demo 003")
        gate = PuntoAcceso.objects.get(nombre="Acceso demo 001")
        resident = client_for("demo_residente_autorizado")
        self.assertEqual(
            resident.post("/api/accesos/movil/", {"acceso": door.pk}).data["resultado"],
            RegistroAccesoResultado.PERMITIDO,
        )
        self.assertEqual(
            client_for("demo_residente_sin_permiso")
            .post("/api/accesos/movil/", {"acceso": door.pk})
            .data["resultado"],
            RegistroAccesoResultado.DENEGADO,
        )
        worker = client_for("demo_trabajador")
        self.assertEqual(
            worker.post("/api/accesos/movil/", {"acceso": gate.pk}).data["resultado"],
            RegistroAccesoResultado.PERMITIDO,
        )
        self.assertEqual(
            worker.post("/api/accesos/movil/", {"acceso": door.pk}).data["resultado"],
            RegistroAccesoResultado.DENEGADO,
        )

        reader = DispositivoAcceso.objects.get(nombre="Lector demo portón")
        uid_response = APIClient().post(
            "/api/accesos/uid/",
            {"acceso": gate.pk, "uid": "RFID-DEMO-TRABAJADOR"},
            HTTP_X_DEVICE_ID=str(reader.pk),
            HTTP_X_DEVICE_KEY="LectorDemoSmartConnect2026",
        )
        self.assertEqual(uid_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(uid_response.data["resultado"], RegistroAccesoResultado.PERMITIDO)

        history = resident.get("/api/registros-acceso/")
        second_page = resident.get("/api/registros-acceso/", {"page": 2})
        self.assertEqual(history.data["count"], 18)
        self.assertEqual(len(history.data["results"]), 10)
        self.assertEqual(len(second_page.data["results"]), 8)

        manager_history = client_for("demo_admin_terreno").get("/api/registros-acceso/")
        self.assertEqual(manager_history.data["count"], 31)

        # La invitación vigente sembrada se canjea por la API pública.
        canje = APIClient().post(
            "/api/accesos/invitacion/",
            {
                "codigo_qr": invitaciones["Invitado Vigente Demo"].codigo_qr,
                "acceso": door.pk,
            },
            format="json",
        )
        self.assertEqual(canje.data["resultado"], RegistroAccesoResultado.PERMITIDO)
        owner_client = client_for("demo_propietario_admin")
        self.assertEqual(
            owner_client.post(
                "/api/invitaciones/",
                {"nombre_invitado": "Camila Soto", "acceso": door.pk},
                format="json",
            ).status_code,
            status.HTTP_201_CREATED,
        )

        operator = client_for("demo_operador")
        self.assertEqual(operator.get("/api/viviendas/").data["count"], 2)
        self.assertEqual(operator.get("/api/puntos-acceso/").data["count"], 4)
        self.assertEqual(
            operator.post("/api/accesos/movil/", {"acceso": gate.pk}).data["resultado"],
            RegistroAccesoResultado.DENEGADO,
        )

        self.assertIn("Semillas listas", output.getvalue())


class InfoEndpointTests(TestCase):
    def test_info_es_publica_y_devuelve_objeto(self):
        response = self.client.get("/api/info/")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsInstance(data, dict)
        self.assertEqual(
            set(data), {"autor", "asignatura", "proyecto", "descripcion", "version"}
        )
        self.assertIsInstance(data["autor"], list)
        self.assertGreaterEqual(len(data["autor"]), 1)
        self.assertEqual(data["proyecto"], "SmartConnect")
        self.assertNotIn("results", data)

    def test_info_ignora_token_invalido(self):
        response = self.client.get("/api/info/", HTTP_AUTHORIZATION="Bearer invalido")
        self.assertEqual(response.status_code, 200)


@override_settings(DEBUG=False)
class ErrorHandlerTests(TestCase):
    def test_ruta_inexistente_devuelve_404_json(self):
        response = self.client.get("/ruta/que/no/existe/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertEqual(
            response.json(),
            {
                "detail": "Recurso no encontrado.",
                "status_code": 404,
                "path": "/ruta/que/no/existe/",
            },
        )

    def test_ruta_api_inexistente_devuelve_404_json(self):
        response = self.client.get("/api/no-existe/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["status_code"], 404)

    def test_objeto_inexistente_devuelve_404_json(self):
        user = get_user_model().objects.create_user("error404", password="clave-segura-123")
        client = APIClient()
        client.force_authenticate(user)
        response = client.get("/api/personas/999999/")
        self.assertEqual(response.status_code, 404)
        self.assertIn("detail", response.json())

    def test_handler500_devuelve_json(self):
        from django.test import RequestFactory
        from smartconnect.errors import error_500

        response = error_500(RequestFactory().get("/x/"))
        self.assertEqual(response.status_code, 500)
        self.assertEqual(response["Content-Type"], "application/json")


class InvitacionEscenarioMixin(AccesoTestMixin):
    """Escenario de invitaciones: propietario administrador, arrendataria y admin."""

    url = "/api/invitaciones/"

    def setUp(self):
        self.crear_escenario()
        User = get_user_model()
        # Propietario administrador de Casa 1 (self.persona es arrendataria de Casa 1).
        self.propietario = Persona.objects.create(nombre="Pablo", apellido="Soto")
        VinculoVivienda.objects.create(
            persona=self.propietario,
            vivienda=self.vivienda,
            rol="propietario_administrador",
        )
        self.cuenta_propietario = User.objects.create_user("propietario", password="x-123456")
        Usuario.objects.create(cuenta=self.cuenta_propietario, persona=self.propietario)
        self.cuenta_arrendatario = User.objects.create_user("arrendatario", password="x-123456")
        Usuario.objects.create(cuenta=self.cuenta_arrendatario, persona=self.persona)
        self.cuenta_admin = User.objects.create_user("admin-terreno", password="x-123456")
        Usuario.objects.create(cuenta=self.cuenta_admin, persona=self.administrador)

    def crear(self, cuenta, acceso, **extra):
        self.client.force_authenticate(user=cuenta)
        body = {"nombre_invitado": "Camila Soto", "acceso": acceso.pk, **extra}
        return self.client.post(self.url, body, format="json")


class InvitacionCreateApiTests(InvitacionEscenarioMixin, APITestCase):
    """POST /api/invitaciones/ y visibilidad de las invitaciones."""

    def test_propietario_administrador_crea_invitacion_de_30_minutos(self):
        antes = timezone.now()
        response = self.crear(self.cuenta_propietario, self.punto_vivienda)
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()
        invitacion = Invitacion.objects.get(pk=data["id"])
        self.assertEqual(data["nombre_invitado"], "Camila Soto")
        self.assertEqual(data["acceso"], self.punto_vivienda.pk)
        self.assertEqual(data["duracion_minutos"], 30)
        self.assertEqual(data["estado"], "vigente")
        self.assertEqual(data["codigo_qr"], invitacion.codigo_qr)
        self.assertGreaterEqual(len(invitacion.codigo_qr), 40)
        self.assertTrue(
            data["link_qr"].endswith(f"/api/invitaciones/{invitacion.pk}/qr/")
        )
        self.assertEqual(invitacion.solicitante, self.propietario)
        self.assertGreaterEqual(invitacion.emitida_en, antes)
        self.assertEqual(
            invitacion.vence_en, invitacion.emitida_en + timedelta(minutes=30)
        )
        self.assertTrue(data["vence_en"].endswith("-03:00"))

    def test_propietario_administrador_puede_invitar_a_acceso_comun(self):
        response = self.crear(self.cuenta_propietario, self.punto_comun)
        self.assertEqual(response.status_code, 201, response.content)

    def test_propietario_administrador_no_invita_a_otra_vivienda_ni_otro_terreno(self):
        for acceso in (self.punto_otra_vivienda, self.punto_sur):
            response = self.crear(self.cuenta_propietario, acceso)
            self.assertEqual(response.status_code, 403, acceso.nombre)
        self.assertFalse(Invitacion.objects.exists())

    def test_arrendatario_no_genera_invitaciones(self):
        response = self.crear(self.cuenta_arrendatario, self.punto_vivienda)
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Invitacion.objects.exists())

    def test_administrador_del_terreno_invita_a_accesos_de_su_terreno(self):
        response = self.crear(self.cuenta_admin, self.punto_otra_vivienda)
        self.assertEqual(response.status_code, 201, response.content)

    def test_usa_la_duracion_predeterminada_vigente_del_terreno(self):
        self.terreno.duracion_invitacion_minutos = 45
        self.terreno.save()
        response = self.crear(self.cuenta_propietario, self.punto_comun)
        self.assertEqual(response.status_code, 201, response.content)
        invitacion = Invitacion.objects.get(pk=response.json()["id"])
        self.assertEqual(invitacion.duracion_minutos, 45)
        self.assertEqual(
            invitacion.vence_en, invitacion.emitida_en + timedelta(minutes=45)
        )

    def test_cliente_no_puede_imponer_duracion_ni_otros_campos(self):
        for extra in (
            {"duracion_minutos": 600},
            {"vence_en": "2030-01-01T00:00:00-03:00"},
            {"codigo_qr": "mi-codigo"},
            {"solicitante": self.administrador.pk},
        ):
            response = self.crear(self.cuenta_propietario, self.punto_vivienda, **extra)
            self.assertEqual(response.status_code, 400, extra)
            self.assertIn(next(iter(extra)), response.json())
        self.assertFalse(Invitacion.objects.exists())

    def test_cuerpo_invalido_devuelve_400(self):
        self.client.force_authenticate(user=self.cuenta_propietario)
        casos = (
            {"nombre_invitado": "Al", "acceso": self.punto_vivienda.pk},
            {"nombre_invitado": "Camila Soto", "acceso": 999999},
            {"acceso": self.punto_vivienda.pk},
            {"nombre_invitado": "Camila Soto"},
        )
        for body in casos:
            response = self.client.post(self.url, body, format="json")
            self.assertEqual(response.status_code, 400, body)
        self.assertFalse(Invitacion.objects.exists())

    def test_acceso_inactivo_devuelve_400(self):
        self.punto_vivienda.activo = False
        self.punto_vivienda.save()
        response = self.crear(self.cuenta_propietario, self.punto_vivienda)
        self.assertEqual(response.status_code, 400)
        self.assertIn("acceso", response.json())

    def test_sin_jwt_devuelve_401(self):
        response = self.client.post(
            self.url,
            {"nombre_invitado": "Camila Soto", "acceso": self.punto_vivienda.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 401)

    def test_cuenta_sin_persona_devuelve_403(self):
        cuenta = get_user_model().objects.create_user("sin-perfil", password="x-123456")
        response = self.crear(cuenta, self.punto_vivienda)
        self.assertEqual(response.status_code, 403)

    def test_solo_solicitante_y_administrador_ven_el_codigo(self):
        creada = self.crear(self.cuenta_propietario, self.punto_vivienda).json()
        detalle = f"{self.url}{creada['id']}/"

        for cuenta in (self.cuenta_propietario, self.cuenta_admin):
            self.client.force_authenticate(user=cuenta)
            response = self.client.get(detalle)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()["codigo_qr"], creada["codigo_qr"])
            listado = self.client.get(self.url).json()
            self.assertEqual(listado["count"], 1)

        self.client.force_authenticate(user=self.cuenta_arrendatario)
        self.assertEqual(self.client.get(detalle).status_code, 404)
        self.assertEqual(self.client.get(self.url).json()["count"], 0)

    def test_invitaciones_no_se_editan_ni_eliminan_por_la_api(self):
        creada = self.crear(self.cuenta_propietario, self.punto_vivienda).json()
        detalle = f"{self.url}{creada['id']}/"
        self.assertEqual(
            self.client.patch(detalle, {"nombre_invitado": "Otro"}, format="json").status_code,
            405,
        )
        self.assertEqual(self.client.delete(detalle).status_code, 405)


class InvitacionQrApiTests(InvitacionEscenarioMixin, APITestCase):
    """GET /api/invitaciones/{id}/qr/ (reutiliza el escenario de creación)."""

    def setUp(self):
        super().setUp()
        self.creada = self.crear(self.cuenta_propietario, self.punto_vivienda).json()
        self.qr_url = f"{self.url}{self.creada['id']}/qr/"

    def test_solicitante_y_administrador_descargan_png_con_el_codigo(self):
        from smartconnect.views import generar_qr_png

        esperado = generar_qr_png(self.creada["codigo_qr"])
        for cuenta in (self.cuenta_propietario, self.cuenta_admin):
            self.client.force_authenticate(user=cuenta)
            response = self.client.get(self.qr_url)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response["Content-Type"], "image/png")
            self.assertEqual(response["Cache-Control"], "no-store")
            self.assertTrue(response.content.startswith(b"\x89PNG"))
            self.assertEqual(response.content, esperado)

    def test_link_qr_de_la_respuesta_apunta_a_la_imagen(self):
        self.client.force_authenticate(user=self.cuenta_propietario)
        response = self.client.get(self.creada["link_qr"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")

    def test_otro_usuario_no_obtiene_la_imagen_aunque_conozca_el_id(self):
        self.client.force_authenticate(user=self.cuenta_arrendatario)
        self.assertEqual(self.client.get(self.qr_url).status_code, 404)

    def test_sin_jwt_devuelve_401_e_inexistente_404(self):
        self.client.force_authenticate(user=None)
        self.assertEqual(self.client.get(self.qr_url).status_code, 401)
        self.client.force_authenticate(user=self.cuenta_propietario)
        self.assertEqual(self.client.get(f"{self.url}999999/qr/").status_code, 404)

    def test_ajustar_duracion_no_cambia_la_imagen(self):
        self.client.force_authenticate(user=self.cuenta_propietario)
        antes = self.client.get(self.qr_url).content
        invitacion = Invitacion.objects.get(pk=self.creada["id"])
        invitacion.duracion_minutos = 60
        invitacion.vence_en = invitacion.emitida_en + timedelta(minutes=60)
        invitacion.save()
        self.assertEqual(self.client.get(self.qr_url).content, antes)


class AccesoInvitacionApiTests(InvitacionEscenarioMixin, APITestCase):
    """POST /api/accesos/invitacion/: canje público del QR."""

    canje_url = "/api/accesos/invitacion/"

    def setUp(self):
        from django.core.cache import cache

        cache.clear()  # reinicia el contador del límite de intentos
        super().setUp()
        creada = self.crear(self.cuenta_propietario, self.punto_vivienda).json()
        self.invitacion = Invitacion.objects.get(pk=creada["id"])
        self.codigo = creada["codigo_qr"]
        self.client.force_authenticate(user=None)

    def canjear(self, codigo=None, acceso=None, **kwargs):
        body = {
            "codigo_qr": self.codigo if codigo is None else codigo,
            "acceso": (acceso or self.punto_vivienda).pk,
        }
        return self.client.post(self.canje_url, body, format="json", **kwargs)

    def assertRechazo(self, response, motivo):
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()
        self.assertEqual(data["resultado"], "denegado")
        self.assertEqual(data["motivo"], motivo)
        self.assertNotIn("persona", data)  # sin datos personales en un rechazo
        self.assertNotIn("invitacion_estado", data)
        return RegistroAcceso.objects.get(pk=data["intento_id"])

    def test_canje_valido_consume_y_registra_el_intento(self):
        response = self.canjear()
        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()
        registro = RegistroAcceso.objects.get(pk=data["intento_id"])
        self.assertEqual(
            data,
            {
                "intento_id": registro.pk,
                "resultado": "permitido",
                "motivo": "Invitación vigente",
                "persona": {"nombre": "Camila Soto", "tipo": "invitado"},
                "acceso": {"id": self.punto_vivienda.pk, "nombre": "Puerta Casa 1"},
                "invitacion_estado": "utilizada",
            },
        )
        self.assertEqual(registro.medio, "qr")
        self.assertEqual(registro.invitacion, self.invitacion)
        self.assertIsNone(registro.persona)
        self.assertIsNone(registro.uid_recibido)
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.estado, "utilizada")
        self.assertEqual(self.invitacion.utilizada_en, registro.fecha_hora)

    def test_segundo_canje_del_mismo_codigo_es_denegado(self):
        self.assertEqual(self.canjear().json()["resultado"], "permitido")
        registro = self.assertRechazo(self.canjear(), "Invitación ya utilizada.")
        self.assertEqual(registro.invitacion, self.invitacion)
        self.assertEqual(RegistroAcceso.objects.filter(medio="qr").count(), 2)

    def test_codigo_desconocido_registra_intento_sin_persona_ni_invitacion(self):
        registro = self.assertRechazo(
            self.canjear(codigo="no-existe"), "Código QR no reconocido."
        )
        self.assertIsNone(registro.invitacion)
        self.assertIsNone(registro.persona)

    def test_otra_puerta_no_consume_la_invitacion(self):
        self.assertRechazo(
            self.canjear(acceso=self.punto_comun),
            "La invitación no corresponde a este acceso.",
        )
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.estado, "vigente")
        self.assertEqual(self.canjear().json()["resultado"], "permitido")

    def test_invitacion_vencida_es_denegada(self):
        pasado = timezone.now() - timedelta(hours=2)
        self.invitacion.emitida_en = pasado
        self.invitacion.vence_en = pasado + timedelta(minutes=30)
        self.invitacion.save()
        self.assertRechazo(self.canjear(), "Invitación vencida.")
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.estado, "vigente")

    def test_invitacion_revocada_es_denegada(self):
        self.invitacion.estado = "revocada"
        self.invitacion.revocada_en = timezone.now()
        self.invitacion.revocada_por = self.propietario
        self.invitacion.save()
        self.assertRechazo(self.canjear(), "Invitación revocada.")

    def test_acceso_deshabilitado_no_consume(self):
        self.punto_vivienda.activo = False
        self.punto_vivienda.save()
        self.assertRechazo(self.canjear(), "El acceso está deshabilitado.")
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.estado, "vigente")

    def test_dos_canjes_simultaneos_solo_uno_tiene_exito(self):
        """Simula que la segunda solicitud leyó la invitación antes del primer canje."""
        from unittest import mock

        lectura_obsoleta = Invitacion.objects.get(pk=self.invitacion.pk)
        self.assertEqual(self.canjear().json()["resultado"], "permitido")
        with mock.patch(
            "smartconnect.views._obtener_invitacion_para_canje",
            return_value=lectura_obsoleta,
        ):
            segundo = self.canjear()
        self.assertRechazo(segundo, "Invitación ya utilizada.")
        self.assertEqual(
            RegistroAcceso.objects.filter(medio="qr", resultado="permitido").count(), 1
        )

    def test_es_publico_aunque_se_envie_un_token_invalido(self):
        response = self.canjear(HTTP_AUTHORIZATION="Bearer token-invalido")
        self.assertEqual(response.status_code, 201)

    def test_solicitudes_malformadas_no_crean_intentos(self):
        casos = (
            ({"acceso": self.punto_vivienda.pk}, 400),
            ({"codigo_qr": self.codigo}, 400),
            ({"codigo_qr": self.codigo, "acceso": "x"}, 400),
            ({"codigo_qr": self.codigo, "acceso": self.punto_vivienda.pk, "persona": 1}, 400),
            ({"codigo_qr": self.codigo, "acceso": 999999}, 404),
        )
        for body, esperado in casos:
            response = self.client.post(self.canje_url, body, format="json")
            self.assertEqual(response.status_code, esperado, body)
        self.assertFalse(RegistroAcceso.objects.exists())
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.estado, "vigente")

    @override_settings(CANJE_QR_RATE="3/minute")
    def test_limita_intentos_del_endpoint_publico(self):
        for _ in range(3):
            self.assertEqual(self.canjear(codigo="adivinar").status_code, 201)
        response = self.canjear(codigo="adivinar")
        self.assertEqual(response.status_code, 429)
        self.assertIn("detail", response.json())
        self.assertEqual(RegistroAcceso.objects.count(), 3)


class InvitacionGestionApiTests(InvitacionEscenarioMixin, APITestCase):
    """Revocación, duración predeterminada del terreno y ajuste de invitaciones."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        super().setUp()
        creada = self.crear(self.cuenta_propietario, self.punto_vivienda).json()
        self.invitacion = Invitacion.objects.get(pk=creada["id"])
        self.codigo = creada["codigo_qr"]
        self.detalle = f"{self.url}{self.invitacion.pk}/"

    # --- utilidades ---------------------------------------------------------
    def como(self, cuenta):
        self.client.force_authenticate(user=cuenta)

    def emitida_hace(self, minutos, duracion):
        emitida = timezone.now() - timedelta(minutes=minutos)
        Invitacion.objects.filter(pk=self.invitacion.pk).update(
            emitida_en=emitida,
            duracion_minutos=duracion,
            vence_en=emitida + timedelta(minutes=duracion),
        )
        self.invitacion.refresh_from_db()

    def canjear(self):
        self.client.force_authenticate(user=None)
        return self.client.post(
            "/api/accesos/invitacion/",
            {"codigo_qr": self.codigo, "acceso": self.punto_vivienda.pk},
            format="json",
        ).json()

    def ajustar(self, cuenta, duracion):
        self.como(cuenta)
        return self.client.post(
            f"{self.detalle}ajustar-duracion/", {"duracion_minutos": duracion}, format="json"
        )

    def cambiar_predeterminado(self, cuenta, duracion, terreno=None):
        self.como(cuenta)
        return self.client.post(
            f"/api/terrenos/{(terreno or self.terreno).pk}/duracion-invitacion/",
            {"duracion_minutos": duracion},
            format="json",
        )

    # --- revocación ---------------------------------------------------------
    def test_solicitante_revoca_y_el_qr_queda_denegado(self):
        self.como(self.cuenta_propietario)
        response = self.client.post(f"{self.detalle}revocar/")
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["estado"], "revocada")
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.revocada_por, self.propietario)
        self.assertIsNotNone(self.invitacion.revocada_en)
        canje = self.canjear()
        self.assertEqual(canje["resultado"], "denegado")
        self.assertEqual(canje["motivo"], "Invitación revocada.")

    def test_administrador_del_terreno_puede_revocar(self):
        self.como(self.cuenta_admin)
        response = self.client.post(f"{self.detalle}revocar/")
        self.assertEqual(response.status_code, 200)
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.revocada_por, self.administrador)

    def test_otro_usuario_no_puede_revocar(self):
        self.como(self.cuenta_arrendatario)
        self.assertEqual(self.client.post(f"{self.detalle}revocar/").status_code, 404)
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.estado, "vigente")

    def test_no_se_revoca_utilizada_revocada_ni_vencida(self):
        self.como(self.cuenta_propietario)
        self.assertEqual(self.client.post(f"{self.detalle}revocar/").status_code, 200)
        segunda = self.client.post(f"{self.detalle}revocar/")
        self.assertEqual(segunda.status_code, 400)
        self.assertIn("estado", segunda.json())

        otra = self.crear(self.cuenta_propietario, self.punto_comun).json()
        self.client.force_authenticate(user=None)
        self.client.post(
            "/api/accesos/invitacion/",
            {"codigo_qr": otra["codigo_qr"], "acceso": self.punto_comun.pk},
            format="json",
        )
        self.como(self.cuenta_propietario)
        self.assertEqual(
            self.client.post(f"{self.url}{otra['id']}/revocar/").status_code, 400
        )

        vencida = self.crear(self.cuenta_propietario, self.punto_comun).json()
        emitida = timezone.now() - timedelta(hours=2)
        Invitacion.objects.filter(pk=vencida["id"]).update(
            emitida_en=emitida, vence_en=emitida + timedelta(minutes=30)
        )
        self.assertEqual(
            self.client.post(f"{self.url}{vencida['id']}/revocar/").status_code, 400
        )

    # --- duración predeterminada del terreno --------------------------------
    def test_administrador_cambia_predeterminado_y_afecta_solo_nuevas(self):
        response = self.cambiar_predeterminado(self.cuenta_admin, 45)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["terreno"]["duracion_invitacion_minutos"], 45)
        cambio = CambioDuracionInvitacion.objects.get()
        self.assertEqual(cambio.alcance, "predeterminado")
        self.assertIsNone(cambio.invitacion)
        self.assertEqual(cambio.terreno, self.terreno)
        self.assertEqual(cambio.cambiado_por, self.administrador)
        self.assertEqual((cambio.valor_anterior, cambio.valor_nuevo), (30, 45))
        self.assertIsNotNone(cambio.fecha_hora)

        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.duracion_minutos, 30)  # la existente no cambia
        nueva = self.crear(self.cuenta_propietario, self.punto_comun).json()
        self.assertEqual(nueva["duracion_minutos"], 45)

    def test_solo_el_administrador_cambia_el_predeterminado(self):
        response = self.cambiar_predeterminado(self.cuenta_propietario, 45)
        self.assertEqual(response.status_code, 403)
        self.terreno.refresh_from_db()
        self.assertEqual(self.terreno.duracion_invitacion_minutos, 30)
        self.assertFalse(CambioDuracionInvitacion.objects.exists())

    def test_predeterminado_valida_limites_y_valor_distinto(self):
        for valor in (0, -5, 1441, "x", None):
            response = self.cambiar_predeterminado(self.cuenta_admin, valor)
            self.assertEqual(response.status_code, 400, valor)
        self.assertEqual(self.cambiar_predeterminado(self.cuenta_admin, 30).status_code, 400)
        self.assertFalse(CambioDuracionInvitacion.objects.exists())

    def test_patch_del_terreno_no_cambia_la_duracion(self):
        self.como(self.cuenta_admin)
        response = self.client.patch(
            f"/api/terrenos/{self.terreno.pk}/",
            {"duracion_invitacion_minutos": 99},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.terreno.refresh_from_db()
        self.assertEqual(self.terreno.duracion_invitacion_minutos, 30)

    # --- ajuste de una invitación vigente -----------------------------------
    def test_ajuste_conserva_emision_recalcula_vencimiento_y_audita(self):
        emitida = self.invitacion.emitida_en
        response = self.ajustar(self.cuenta_admin, 90)
        self.assertEqual(response.status_code, 200, response.content)
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.emitida_en, emitida)
        self.assertEqual(self.invitacion.duracion_minutos, 90)
        self.assertEqual(self.invitacion.vence_en, emitida + timedelta(minutes=90))
        self.assertEqual(response.json()["codigo_qr"], self.codigo)
        cambio = CambioDuracionInvitacion.objects.get()
        self.assertEqual(cambio.alcance, "invitacion")
        self.assertEqual(cambio.invitacion, self.invitacion)
        self.assertEqual(cambio.cambiado_por, self.administrador)
        self.assertEqual((cambio.valor_anterior, cambio.valor_nuevo), (30, 90))

    def test_qr_original_usa_el_vencimiento_ajustado(self):
        # Emitida hace 40 min con 60 de duración: sigue vigente.
        self.emitida_hace(40, 60)
        self.assertEqual(self.ajustar(self.cuenta_admin, 30).status_code, 200)
        canje = self.canjear()  # mismo código, ahora vencido
        self.assertEqual(canje["motivo"], "Invitación vencida.")

        self.emitida_hace(40, 45)
        self.assertEqual(self.ajustar(self.cuenta_admin, 120).status_code, 200)
        self.assertEqual(self.canjear()["resultado"], "permitido")

    def test_rechaza_ajuste_sin_permiso(self):
        self.assertEqual(self.ajustar(self.cuenta_propietario, 60).status_code, 403)
        self.assertEqual(self.ajustar(self.cuenta_arrendatario, 60).status_code, 404)
        self.client.force_authenticate(user=None)
        self.assertEqual(
            self.client.post(
                f"{self.detalle}ajustar-duracion/", {"duracion_minutos": 60}, format="json"
            ).status_code,
            401,
        )
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.duracion_minutos, 30)
        self.assertFalse(CambioDuracionInvitacion.objects.exists())

    def test_rechaza_duracion_invalida(self):
        for valor in (0, 1441, "x"):
            self.assertEqual(self.ajustar(self.cuenta_admin, valor).status_code, 400, valor)
        self.assertEqual(self.ajustar(self.cuenta_admin, 30).status_code, 400)
        self.assertFalse(CambioDuracionInvitacion.objects.exists())

    def test_no_ajusta_consumida_revocada_ni_vencida(self):
        self.assertEqual(self.canjear()["resultado"], "permitido")
        response = self.ajustar(self.cuenta_admin, 60)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["estado"], "La invitación ya fue utilizada.")

        revocada = self.crear(self.cuenta_propietario, self.punto_comun).json()
        self.como(self.cuenta_propietario)
        self.client.post(f"{self.url}{revocada['id']}/revocar/")
        self.como(self.cuenta_admin)
        self.assertEqual(
            self.client.post(
                f"{self.url}{revocada['id']}/ajustar-duracion/",
                {"duracion_minutos": 60},
                format="json",
            ).status_code,
            400,
        )

        vencida = self.crear(self.cuenta_propietario, self.punto_comun).json()
        emitida = timezone.now() - timedelta(hours=2)
        Invitacion.objects.filter(pk=vencida["id"]).update(
            emitida_en=emitida, vence_en=emitida + timedelta(minutes=30)
        )
        self.como(self.cuenta_admin)
        response = self.client.post(
            f"{self.url}{vencida['id']}/ajustar-duracion/",
            {"duracion_minutos": 600},
            format="json",
        )
        self.assertEqual(response.status_code, 400)  # no se reactiva
        self.assertEqual(Invitacion.objects.get(pk=vencida["id"]).duracion_minutos, 30)
        self.assertFalse(CambioDuracionInvitacion.objects.exists())

    # --- auditoría ----------------------------------------------------------
    def test_auditoria_visible_solo_para_el_administrador(self):
        self.cambiar_predeterminado(self.cuenta_admin, 45)
        self.ajustar(self.cuenta_admin, 60)
        self.como(self.cuenta_admin)
        datos = self.client.get("/api/cambios-duracion/").json()
        self.assertEqual(datos["count"], 2)
        self.assertEqual(datos["results"][0]["alcance"], "invitacion")  # más reciente primero
        self.como(self.cuenta_propietario)
        self.assertEqual(self.client.get("/api/cambios-duracion/").json()["count"], 0)
        self.assertEqual(
            self.client.post("/api/cambios-duracion/", {}, format="json").status_code, 405
        )


class OperadorPermisosApiTests(AccesoTestMixin, APITestCase):
    """Perfil Operador: consulta maestros de su terreno, sin modificarlos."""

    def setUp(self):
        self.crear_escenario()
        self.operador = Persona.objects.create(nombre="Olga", apellido="Mena")
        self.vinculo = VinculoLaboral.objects.create(
            persona=self.operador,
            terreno=self.terreno,
            funcion="Operadora",
            perfil="operador",
        )
        self.ajena = Persona.objects.create(nombre="Persona", apellido="Ajena")
        VinculoVivienda.objects.create(
            persona=self.ajena, vivienda=self.vivienda_sur, rol="propietario"
        )
        cuenta = get_user_model().objects.create_user("operadora", password="x-123456")
        Usuario.objects.create(cuenta=cuenta, persona=self.operador)
        self.client.force_authenticate(user=cuenta)

    def ids(self, url):
        data = self.client.get(url, {"page_size": 100}).json()
        return {item["id"] for item in data["results"]}

    def test_consulta_los_cuatro_maestros_de_su_terreno(self):
        self.assertEqual(self.ids("/api/terrenos/"), {self.terreno.pk})
        self.assertEqual(
            self.ids("/api/viviendas/"), {self.vivienda.pk, self.otra_vivienda.pk}
        )
        self.assertEqual(
            self.ids("/api/puntos-acceso/"),
            {self.punto_vivienda.pk, self.punto_otra_vivienda.pk, self.punto_comun.pk},
        )
        personas = self.ids("/api/personas/")
        self.assertIn(self.persona.pk, personas)  # residente del terreno
        self.assertIn(self.administrador.pk, personas)
        self.assertIn(self.operador.pk, personas)
        self.assertNotIn(self.ajena.pk, personas)  # solo vive en otro terreno

        self.assertEqual(
            self.client.get(f"/api/viviendas/{self.vivienda_sur.pk}/").status_code, 404
        )
        self.assertEqual(
            self.client.get(f"/api/puntos-acceso/{self.punto_sur.pk}/").status_code, 404
        )

    def test_no_crea_edita_ni_elimina_maestros(self):
        crear = self.client.post(
            "/api/viviendas/",
            {"terreno": self.terreno.pk, "identificador": "Casa 9", "tipo": "casa"},
            format="json",
        )
        self.assertEqual(crear.status_code, 403)
        editar = self.client.patch(
            f"/api/puntos-acceso/{self.punto_comun.pk}/", {"nombre": "Otro"}, format="json"
        )
        self.assertEqual(editar.status_code, 403)
        self.assertEqual(
            self.client.delete(f"/api/viviendas/{self.vivienda.pk}/").status_code, 403
        )
        self.assertEqual(
            self.client.patch(
                f"/api/terrenos/{self.terreno.pk}/", {"nombre": "Otro"}, format="json"
            ).status_code,
            403,
        )
        self.punto_comun.refresh_from_db()
        self.assertEqual(self.punto_comun.nombre, "Portón común")

    def test_no_ve_datos_sensibles_ni_historial_ajeno(self):
        self.assertEqual(self.client.get("/api/credenciales-rfid/").json()["count"], 0)
        RegistroAcceso.objects.create(
            punto_acceso=self.punto_comun,
            fecha_hora=timezone.now(),
            medio="movil",
            resultado="permitido",
            motivo="Residente del terreno en un acceso común.",
            persona=self.persona,
        )
        self.assertEqual(self.client.get("/api/registros-acceso/").json()["count"], 0)

    def test_ingreso_sigue_las_reglas_del_dominio(self):
        response = self.client.post(
            "/api/accesos/movil/", {"acceso": self.punto_comun.pk}, format="json"
        )
        self.assertEqual(response.json()["resultado"], "denegado")

    def test_trabajador_o_vinculo_inactivo_no_tienen_esta_vista(self):
        self.vinculo.perfil = "trabajador"
        self.vinculo.save()
        self.assertEqual(self.ids("/api/viviendas/"), set())
        self.vinculo.perfil = "operador"
        self.vinculo.activo = False
        self.vinculo.save()
        self.assertEqual(self.ids("/api/viviendas/"), set())
        self.assertEqual(self.ids("/api/puntos-acceso/"), set())


class PropietarioAdministradorRolApiTests(InvitacionEscenarioMixin, APITestCase):
    """El propietario administrador no reparte ni quita su propio rol."""

    vinculos = "/api/vinculos-vivienda/"

    def setUp(self):
        super().setUp()
        self.nuevo = Persona.objects.create(nombre="Nora", apellido="Vidal")
        self.otro_admin = Persona.objects.create(nombre="Omar", apellido="Lagos")
        VinculoVivienda.objects.create(
            persona=self.otro_admin,
            vivienda=self.vivienda,
            rol="propietario_administrador",
        )

    def vinculo(self, persona):
        return f"{self.vinculos}{persona.pk}-{self.vivienda.pk}/"

    def test_propietario_administrador_asigna_roles_comunes(self):
        self.client.force_authenticate(user=self.cuenta_propietario)
        for rol in ("propietario", "arrendatario", "conviviente"):
            VinculoVivienda.objects.filter(persona=self.nuevo).delete()
            response = self.client.post(
                self.vinculos,
                {"persona": self.nuevo.pk, "vivienda": self.vivienda.pk, "rol": rol},
                format="json",
            )
            self.assertEqual(response.status_code, 201, rol)
        cambio = self.client.patch(
            self.vinculo(self.persona), {"rol": "propietario"}, format="json"
        )
        self.assertEqual(cambio.status_code, 200)
        self.assertEqual(self.client.delete(self.vinculo(self.nuevo)).status_code, 204)

    def test_propietario_administrador_no_crea_ni_asciende_otro(self):
        self.client.force_authenticate(user=self.cuenta_propietario)
        crear = self.client.post(
            self.vinculos,
            {
                "persona": self.nuevo.pk,
                "vivienda": self.vivienda.pk,
                "rol": "propietario_administrador",
            },
            format="json",
        )
        self.assertEqual(crear.status_code, 403)
        ascender = self.client.patch(
            self.vinculo(self.persona), {"rol": "propietario_administrador"}, format="json"
        )
        self.assertEqual(ascender.status_code, 403)
        self.assertEqual(
            VinculoVivienda.objects.get(persona=self.persona).rol, "arrendatario"
        )

    def test_propietario_administrador_no_degrada_ni_elimina_otro(self):
        self.client.force_authenticate(user=self.cuenta_propietario)
        degradar = self.client.patch(
            self.vinculo(self.otro_admin), {"rol": "arrendatario"}, format="json"
        )
        self.assertEqual(degradar.status_code, 403)
        self.assertEqual(self.client.delete(self.vinculo(self.otro_admin)).status_code, 403)
        self.assertEqual(
            VinculoVivienda.objects.get(persona=self.otro_admin).rol,
            "propietario_administrador",
        )

    def test_administrador_del_terreno_gestiona_el_rol(self):
        self.client.force_authenticate(user=self.cuenta_admin)
        crear = self.client.post(
            self.vinculos,
            {
                "persona": self.nuevo.pk,
                "vivienda": self.vivienda.pk,
                "rol": "propietario_administrador",
            },
            format="json",
        )
        self.assertEqual(crear.status_code, 201)
        self.assertEqual(
            self.client.patch(
                self.vinculo(self.otro_admin), {"rol": "propietario"}, format="json"
            ).status_code,
            200,
        )
        self.assertEqual(self.client.delete(self.vinculo(self.nuevo)).status_code, 204)


class CanjeAutoridadSolicitanteApiTests(InvitacionEscenarioMixin, APITestCase):
    """Al canjear se vuelve a comprobar que el solicitante pueda autorizar el acceso."""

    def setUp(self):
        from django.core.cache import cache

        cache.clear()
        super().setUp()
        creada = self.crear(self.cuenta_propietario, self.punto_vivienda).json()
        self.invitacion = Invitacion.objects.get(pk=creada["id"])
        self.codigo = creada["codigo_qr"]
        self.client.force_authenticate(user=None)

    def canjear(self):
        return self.client.post(
            "/api/accesos/invitacion/",
            {"codigo_qr": self.codigo, "acceso": self.punto_vivienda.pk},
            format="json",
        ).json()

    def test_solicitante_que_deja_la_vivienda_invalida_su_qr(self):
        VinculoVivienda.objects.filter(persona=self.propietario).delete()
        canje = self.canjear()
        self.assertEqual(canje["resultado"], "denegado")
        self.assertEqual(canje["motivo"], "El solicitante ya no puede autorizar este acceso.")
        self.assertNotIn("persona", canje)
        self.invitacion.refresh_from_db()
        self.assertEqual(self.invitacion.estado, "vigente")  # no se consume

    def test_solicitante_degradado_invalida_su_qr(self):
        VinculoVivienda.objects.filter(persona=self.propietario).update(rol="propietario")
        self.assertEqual(self.canjear()["resultado"], "denegado")

    def test_solicitante_con_autoridad_sigue_funcionando(self):
        self.assertEqual(self.canjear()["resultado"], "permitido")
