from rest_framework import status
from rest_framework.test import APITestCase


class PersonaApiTests(APITestCase):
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
