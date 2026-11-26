# djanngo-p2c1-Evaluacion2

## API REST

La API usa Django REST Framework y expone estos recursos:

- `personas`
- `terrenos`
- `viviendas`
- `puntos-acceso`
- `vinculos-laborales`

Cada recurso permite `GET` y `POST` en `/api/{recurso}/`, además de `GET`,
`PUT`, `PATCH` y `DELETE` en `/api/{recurso}/{id}/`. Los endpoints están
protegidos con JWT.

Registra una cuenta con `POST /api/registro/`, enviando `username`, `password`,
`nombre` y `apellido`; `email` es opcional. El endpoint público crea la cuenta
Django, una `Persona` y su vínculo `Usuario` en una sola operación. La
contraseña se valida con las reglas de Django y no se devuelve en la respuesta.

Luego obtén tokens con `POST /api/token/` usando `username` y `password`, y
envía el access token en `Authorization: Bearer <access>`. Renueva el token de
acceso con `POST /api/token/refresh/` y el refresh token. Las cuentas existentes
también pueden seguir administrándose desde Django Admin.

Por ahora JWT autentica y protege los CRUD, pero cualquier cuenta autenticada
puede operar todos sus recursos. Los permisos por terreno y vivienda descritos
en el caso quedan pendientes de definir e implementar; no desplegar con esta
política como autorización final.

Las relaciones se envían como IDs de los recursos relacionados. Un punto de
acceso puede omitir `vivienda` para representar un acceso común, pero si se
asigna una vivienda debe pertenecer al mismo terreno. La API responde `409
Conflict` cuando se intenta eliminar un terreno que aún tiene registros
relacionados.

Los campos de texto de estos modelos aceptan hasta 100 caracteres. Antes de
usar estos endpoints, aplica las migraciones con `python manage.py migrate`.

## Modelos del dominio

El modelo incluye personas, terrenos, viviendas y puntos de acceso; los vínculos
de vivienda y laborales; permisos de punto; usuarios asociados a una cuenta
Django y una persona; credenciales RFID; visitas; y registros de acceso. Los
vínculos de vivienda y permisos de punto usan claves primarias compuestas, como
en el diagrama entidad–relación.

Las reglas de dominio validan que vivienda y punto de acceso pertenezcan al
mismo terreno, que un permiso corresponda a un vínculo laboral activo y a un
punto de su terreno, y que persona, credencial, visita y punto sean coherentes
en un registro de acceso. Los roles de vivienda y los resultados de acceso
tienen valores definidos; un acceso denegado requiere un motivo.

Al desactivar un vínculo laboral se conservan sus permisos existentes, pero no
deben autorizar accesos mientras el vínculo esté inactivo. Las nuevas
asignaciones a vínculos inactivos se rechazan. Cuando se incorpore el flujo de
autorización de accesos, debe comprobar que el vínculo laboral del permiso
siga activo.

## Configuración de base de datos

Sin un archivo `.env`, el proyecto usa SQLite en `db.sqlite3`. Para conectarlo a
MySQL, copia `.env.example` como `.env` y completa `DB_NAME`, `DB_USER`,
`DB_PASSWORD`, `DB_HOST` y `DB_PORT`. El archivo `.env` está excluido de Git;
no subas credenciales ni claves reales al repositorio.