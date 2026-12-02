# djanngo-p2c1-Evaluacion2

## API REST

La API usa Django REST Framework y expone estos recursos:

- `personas`
- `credenciales-rfid`
- `dispositivos-acceso`
- `usuarios`
- `terrenos`
- `viviendas`
- `puntos-acceso`
- `permisos-punto`
- `vinculos-laborales`
- `vinculos-vivienda`
- `visitas`
- `registros-acceso`

Los recursos de administración requieren una cuenta autenticada y aplican
alcance por rol. Las cuentas `staff` pueden administrar todos los recursos,
excepto los registros de acceso, que son de solo lectura por API. El
administrador de un terreno puede modificar sus viviendas, puntos, vínculos
laborales, permisos, credenciales y visitas; también puede actualizar su
terreno. El rol `propietario_administrador` puede administrar vínculos de
personas y visitas de su vivienda. Los demás usuarios solo consultan los
recursos asociados a su persona, vivienda o trabajo. La creación de terrenos,
personas, usuarios y dispositivos queda reservada a `staff`.
La asignación inicial de administradores de vivienda debe hacerla `staff` o
el administrador del terreno.

El CRUD de `/api/usuarios/` administra la cuenta Django y su `Persona`
asociada y está reservado para cuentas `staff`. Para crear un usuario envía
`username`, `password`, `nombre` y `apellido`; `email` es opcional. En las
actualizaciones, `password` es opcional y, si se envía, se valida y almacena
como hash. Eliminar un usuario elimina su cuenta y su persona; responde `409
Conflict` si la persona tiene registros relacionados que impiden eliminarla.

El CRUD de `/api/credenciales-rfid/` permite gestionar credenciales mediante
`titular` (ID de Persona), `uid` y `estado`. El `uid` debe ser único.

El CRUD de `/api/vinculos-vivienda/` recibe `persona`, `vivienda` y `rol`.
Como su clave primaria es compuesta, el identificador de detalle tiene el
formato `{persona_id}-{vivienda_id}`, por ejemplo
`/api/vinculos-vivienda/2-5/`. La persona y la vivienda no se pueden cambiar
al actualizar el vínculo; para cambiar la asociación, elimina y crea el vínculo.

El CRUD de `/api/permisos-punto/` recibe `vinculo_laboral` y `punto_acceso`.
Su identificador compuesto usa el formato
`{vinculo_laboral_id}-{punto_acceso_id}`. Solo se permiten vínculos laborales
activos y puntos de acceso del mismo terreno; actualizar puede reemplazar la
asociación, y la respuesta incluye el nuevo identificador.

El CRUD de `/api/visitas/` recibe `visitante`, `vivienda_destino`,
`registrada_por` (IDs de sus recursos relacionados), `fecha_hora_registro` y,
opcionalmente, `fecha_hora_salida`. Al crear una visita, el propietario
administrador autenticado queda registrado automáticamente como responsable;
el cliente no puede suplantarlo.

`/api/registros-acceso/` es de solo lectura para preservar el historial. Los
intentos RFID guardan también el dispositivo lector que los reportó. Se
consulta con los filtros opcionales `persona`, `terreno`, `punto_acceso`,
`desde` y `hasta`; las fechas deben enviarse en formato ISO 8601. Los registros
se generan mediante `/api/solicitudes-acceso/`, no con POST/PUT/PATCH/DELETE
directos al historial. Un lector con registros no se puede eliminar; debe
desactivarse para conservar la referencia histórica.

`POST /api/solicitudes-acceso/` evalúa y registra un intento de acceso. Para
RFID recibe `punto_acceso`, `dispositivo`, `canal: "rfid"` y `uid_recibido`,
además del encabezado `X-Device-Key`. El dispositivo debe estar activo y
asociado a ese punto. Un UID desconocido o una credencial cuyo `estado` no sea
`activa` se registra como denegado, conservando el UID recibido. La app envía
un JWT y recibe `punto_acceso`, `canal: "app"` y
`proximidad_confirmada` (booleano); la persona se obtiene del perfil JWT, no
de un ID enviado por el cliente. Este booleano es solo una simulación: no
comprueba ubicación real. Cada intento autenticado y válido devuelve
`201 Created`, incluso si la autorización se deniega.

`POST /api/dispositivos-acceso/` está reservado a `staff` y crea un lector
asociado a un punto. La respuesta incluye su clave aleatoria una sola vez; la
base de datos almacena únicamente el hash. Si se pierde, staff puede rotarla
con `POST /api/dispositivos-acceso/{id}/rotar-clave/`; la clave anterior deja
de funcionar. No incluyas estas claves en el repositorio ni en logs.

Reglas de autorización iniciales: un vínculo con una vivienda permite usar los
puntos asociados a esa vivienda y los puntos comunes del mismo terreno; no
permite usar el punto privado de otra vivienda. Un trabajador necesita un
vínculo laboral activo y un permiso para ese punto. Un visitante necesita una
credencial activa y una visita registrada, aún sin fecha de salida, para la
vivienda de destino; también puede usar un punto común de ese terreno. La
persona que administra el terreno no recibe acceso físico automáticamente:
administrar el terreno y administrar vínculos de una vivienda son
responsabilidades distintas. Estas son reglas iniciales del proyecto y deben
revisarse con el docente.

El alcance de esta evaluación es la API REST: la respuesta registra la
decisión de autorización, no una apertura física. No se implementan ni se
requieren para este entregable el control del portón ni la verificación real
de ubicación. `proximidad_confirmada` es una simulación para probar el flujo y
no debe tratarse como una medida de seguridad. La clave individual autentica
al lector ante la API; en un despliegue real, su transporte debe protegerse
con HTTPS.

Registra una cuenta con `POST /api/registro/`, enviando `username`, `password`,
`nombre` y `apellido`; `email` es opcional. El endpoint público crea la cuenta
Django, una `Persona` y su vínculo `Usuario` en una sola operación. La
contraseña se valida con las reglas de Django y no se devuelve en la respuesta.

Luego obtén tokens con `POST /api/token/` usando `username` y `password`, y
envía el access token en `Authorization: Bearer <access>`. Renueva el token de
acceso con `POST /api/token/refresh/` y el refresh token. Las cuentas existentes
también pueden seguir administrándose desde Django Admin.

`/api/registro/` sigue siendo público para permitir crear cuentas; un usuario
nuevo solo puede consultar datos asociados a su propia persona hasta que se le
asigne un vínculo de vivienda o laboral. Los lectores RFID usan su clave de
dispositivo; la app usa JWT.

Las relaciones se envían como IDs de los recursos relacionados. Un punto de
acceso puede omitir `vivienda` para representar un acceso común, pero si se
asigna una vivienda debe pertenecer al mismo terreno. La API responde `409
Conflict` cuando se intenta eliminar un terreno que aún tiene registros
relacionados.

Los campos de texto del dominio aceptan hasta 100 caracteres. Aplica las
migraciones con `python manage.py migrate`. Para crear una cuenta inicial con
permisos administrativos, ejecuta `python manage.py createsuperuser`.

## Modelos del dominio

El modelo incluye personas, terrenos, viviendas y puntos de acceso; vínculos
de vivienda y laborales; permisos de punto; usuarios asociados a una cuenta
Django y una persona; credenciales RFID; dispositivos lectores; visitas; y
registros de acceso. Los vínculos de vivienda y permisos de punto usan claves
primarias compuestas, como en el diagrama entidad–relación.

Las reglas de dominio validan que vivienda y punto de acceso pertenezcan al
mismo terreno, que un permiso corresponda a un vínculo laboral activo y a un
punto de su terreno, y que persona, credencial, visita y punto sean coherentes
en un registro de acceso. Los roles de vivienda incluyen `conviviente` para
representar a quien vive allí sin ser propietario ni arrendatario. Los canales
son `rfid` o `app`; los resultados de acceso tienen valores definidos y un
acceso denegado requiere un motivo.

Al desactivar un vínculo laboral se conservan sus permisos existentes, pero no
autorizan solicitudes de acceso mientras el vínculo esté inactivo. Las nuevas
asignaciones a vínculos inactivos se rechazan.

## Configuración de base de datos

Sin un archivo `.env`, el proyecto usa SQLite en `db.sqlite3`. Para conectarlo a
MySQL, copia `.env.example` como `.env` y completa `DB_NAME`, `DB_USER`,
`DB_PASSWORD`, `DB_HOST` y `DB_PORT`. El archivo `.env` está excluido de Git;
no subas credenciales ni claves reales al repositorio.