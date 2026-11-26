from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from .models import (
    CredencialRFID,
    Persona,
    PermisoPunto,
    PuntoAcceso,
    RegistroAcceso,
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

        create_response = self.client.post(
            "/api/personas/",
            {"nombre": "Ana", "apellido": "Pérez"},
            format="json",
            HTTP_AUTHORIZATION=f"Bearer {token_response.data['access']}",
        )
        self.assertEqual(create_response.status_code, status.HTTP_201_CREATED)
        self.assertTrue(Persona.objects.filter(nombre="Ana", apellido="Pérez").exists())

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
