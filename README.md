# djanngo-p2c1-Evaluacion2

## API de personas

La API REST de personas usa Django REST Framework y expone:

- `GET /api/personas/`: listar personas.
- `POST /api/personas/`: crear una persona.
- `GET /api/personas/{id}/`: consultar una persona.
- `PUT` o `PATCH /api/personas/{id}/`: actualizar una persona.
- `DELETE /api/personas/{id}/`: eliminar una persona.

Los campos `nombre` y `apellido` son obligatorios y aceptan hasta 100 caracteres.
Antes de usar estos endpoints, aplica las migraciones con `python manage.py migrate`.

## Configuración de base de datos

Sin un archivo `.env`, el proyecto usa SQLite en `db.sqlite3`. Para conectarlo a
MySQL, copia `.env.example` como `.env` y completa `DB_NAME`, `DB_USER`,
`DB_PASSWORD`, `DB_HOST` y `DB_PORT`. El archivo `.env` está excluido de Git;
no subas credenciales ni claves reales al repositorio.