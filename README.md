# SmartConnect API

API RESTful con Django REST Framework para el control de acceso a terrenos y
viviendas del caso SmartConnect (Programación Back End TI3041, Unidad 3).

- **Autor:** Benjamin Ocaranza (trabajo individual).
- **URL base en AWS:** `http://13.216.91.39` (por ejemplo
  `http://13.216.91.39/api/info/`). Ver [Despliegue en AWS](#despliegue-en-aws).
- **Stack:** Python, Django 5.2, Django REST Framework, Simple JWT, MySQL/MariaDB.

## Instalación local

Requisitos: Python 3.10 o superior y, para usar MySQL, un servidor MySQL o
MariaDB (por ejemplo MAMP). Sin `.env` el proyecto usa SQLite.

```bash
git clone https://github.com/BIOCISHERE/django-evaluacion4-smartconnect.git
cd django-evaluacion4-smartconnect
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # completar SECRET_KEY y los datos DB_*
python manage.py migrate
python manage.py seed_demo         # requiere DEBUG=True en el .env
python manage.py createsuperuser   # opcional, para /admin/
python manage.py runserver
```

La API queda en `http://127.0.0.1:8000/api/`. Las cuentas de prueba y sus
escenarios están en [Semillas para la demostración](#semillas-para-la-demostración).

Pruebas automáticas: `python manage.py test smartconnect`.

### Variables de entorno

| Variable | Uso | Local | AWS |
| --- | --- | --- | --- |
| `SECRET_KEY` | Clave de Django (obligatoria con `DEBUG=False`) | opcional | clave nueva y secreta |
| `DEBUG` | Modo depuración | `True` | `False` |
| `ALLOWED_HOSTS` | Hosts permitidos, separados por coma | `localhost,127.0.0.1` | IP pública |
| `DB_ENGINE` | `django.db.backends.sqlite3` o `django.db.backends.mysql` | según el caso | `mysql` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Conexión MySQL/MariaDB | MAMP | MariaDB local (`127.0.0.1:3306`) |
| `NUM_PROXIES` | Proxies delante de Django (IP real del cliente) | `0` | `1` (NGINX) |
| `CANJE_QR_RATE` | Límite del canje público de QR por IP | `10/minute` | `10/minute` |
| `CACHE_DIR` | Carpeta de la caché en archivos (opcional) | `.cache/` | `.cache/` |

Los valores reales solo existen en el `.env` de cada equipo; el repositorio
incluye únicamente `.env.example`, sin secretos.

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
- `registros-acceso`

Los recursos de administración requieren una cuenta autenticada y aplican
alcance por rol. Las cuentas `staff` pueden administrar todos los recursos,
excepto los registros de acceso, que son de solo lectura por API. El
administrador de un terreno puede modificar sus viviendas, puntos, vínculos
laborales, permisos y credenciales; también puede actualizar su
terreno. El rol `propietario_administrador` puede administrar vínculos de
personas de su vivienda. Los demás usuarios solo consultan los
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

### Crear invitaciones

`POST /api/invitaciones/` requiere JWT (`Authorization: Bearer <access>`). El
cuerpo admite solo `nombre_invitado` (mínimo 3 caracteres) y `acceso` (ID del
punto de acceso):

```json
{"nombre_invitado": "Camila Soto", "acceso": 12}
```

Quién puede invitar a un acceso:

- El administrador del terreno, a cualquier acceso de su terreno.
- El propietario administrador de una vivienda, a la puerta privada de esa
  vivienda y a los accesos comunes (sin vivienda) de su terreno.
- Propietarios normales, arrendatarios, convivientes y trabajadores no generan
  invitaciones.

El servidor fija el solicitante (la persona del JWT), la emisión, la duración
predeterminada vigente del terreno, el vencimiento, el estado `vigente` y un
`codigo_qr` aleatorio. Si el cliente envía `duracion_minutos`, `vence_en`,
`codigo_qr`, `solicitante` u otro campo, se responde `400`.

Respuesta `201`:

```json
{
  "id": 42,
  "nombre_invitado": "Camila Soto",
  "acceso": 12,
  "solicitante": 7,
  "duracion_minutos": 30,
  "emitida_en": "2026-12-03T12:00:00-03:00",
  "vence_en": "2026-12-03T12:30:00-03:00",
  "estado": "vigente",
  "link_qr": "http://127.0.0.1:8000/api/invitaciones/42/qr/",
  "codigo_qr": "codigo-aleatorio-largo"
}
```

Códigos: `201` creada; `400` cuerpo inválido, acceso inexistente o inactivo, o
campos no permitidos; `401` sin JWT; `403` sin autoridad sobre ese acceso o
cuenta sin persona asociada.

`GET /api/invitaciones/` y `GET /api/invitaciones/{id}/` muestran solo las
invitaciones del solicitante o de los terrenos que administra (otro usuario
recibe `404` aunque conozca el ID). El listado se pagina y ordena con
`?ordering=` sobre `id`, `emitida_en`, `vence_en`, `estado`, `nombre_invitado` y
`acceso`; por defecto `-emitida_en` con desempate `-id`. Las invitaciones no se
editan ni eliminan por la API (`405`).

`GET /api/invitaciones/{id}/qr/` (la URL de `link_qr`) requiere JWT y devuelve
la imagen PNG del QR, que codifica exactamente el valor de `codigo_qr`. Solo la
obtienen el solicitante y el administrador del terreno; otro usuario recibe
`404` aunque conozca el ID. Se responde con `Cache-Control: no-store` porque el
código funciona como credencial. Ajustar la duración no cambia la imagen: el
servidor consulta el vencimiento actualizado al canjear. La imagen se genera con
`segno` (incluida en `requirements.txt`).

### Revocar invitaciones y ajustar duraciones

Todas requieren JWT. Ninguna reactiva invitaciones utilizadas, revocadas o
vencidas (responden `400` con el campo `estado`).

| Operación | Ruta | Quién |
|---|---|---|
| Revocar | `POST /api/invitaciones/{id}/revocar/` (sin cuerpo) | Solicitante o administrador del terreno |
| Cambiar duración predeterminada | `POST /api/terrenos/{id}/duracion-invitacion/` `{"duracion_minutos": 45}` | Administrador del terreno |
| Ajustar una invitación vigente | `POST /api/invitaciones/{id}/ajustar-duracion/` `{"duracion_minutos": 60}` | Administrador del terreno |
| Consultar la auditoría | `GET /api/cambios-duracion/` | Administrador del terreno (solo lectura) |

- La duración válida va de 1 a 1440 minutos; un valor igual al actual también
  responde `400`.
- Cambiar el predeterminado solo afecta a las invitaciones nuevas. El campo
  `duracion_invitacion_minutos` se muestra en `/api/terrenos/` pero es de solo
  lectura en `PUT`/`PATCH`: solo se cambia por la ruta dedicada.
- Ajustar una invitación conserva `emitida_en` y recalcula `vence_en`; el QR no
  cambia y el canje usa el vencimiento nuevo.
- Cada cambio de duración crea un `CambioDuracionInvitacion` con alcance
  (`predeterminado` o `invitacion`), terreno, invitación, quién (`cambiado_por`),
  cuándo (`fecha_hora`) y los valores anterior y nuevo.
- Códigos: `200` aplicado; `400` duración inválida o invitación no vigente;
  `401` sin JWT; `403` sin rol suficiente; `404` invitación o terreno fuera del
  ámbito del usuario.

### Canje público de invitaciones (QR)

`POST /api/accesos/invitacion/` es público: no requiere JWT ni cuenta del
invitado (un token enviado se ignora). El código funciona como credencial.

```json
{"codigo_qr": "codigo-aleatorio-largo", "acceso": 12}
```

Se verifica, en este orden: código existente, puerta de la invitación, revocación,
uso previo, vencimiento (calculado con `vence_en` actual) y acceso habilitado.
Un canje permitido marca la invitación como `utilizada` y guarda el intento en la
misma transacción. La fila se bloquea con `select_for_update` y el consumo es una
actualización condicional (`estado = vigente`), así dos solicitudes simultáneas
no pueden tener éxito. Un rechazo también queda registrado, pero no consume la
invitación (por ejemplo, intentar otra puerta).

Respuesta `201` permitida:

```json
{
  "intento_id": 85,
  "resultado": "permitido",
  "motivo": "Invitación vigente",
  "persona": {"nombre": "Camila Soto", "tipo": "invitado"},
  "acceso": {"id": 12, "nombre": "Portón principal"},
  "invitacion_estado": "utilizada"
}
```

Respuesta `201` denegada, sin datos personales:

```json
{"intento_id": 86, "resultado": "denegado", "motivo": "Invitación ya utilizada.", "acceso": {"id": 12, "nombre": "Portón principal"}}
```

Motivos de rechazo: `Código QR no reconocido.`, `La invitación no corresponde a
este acceso.`, `Invitación revocada.`, `Invitación ya utilizada.`,
`Invitación vencida.`, `El solicitante ya no puede autorizar este acceso.` (la
autoridad del solicitante se vuelve a comprobar al canjear, por ejemplo si dejó
la vivienda) y `El acceso está deshabilitado.`. El historial guarda medio
`qr`, la invitación (de la que salen invitado y solicitante) y nunca el código;
un código desconocido queda sin persona ni invitación.

Códigos: `201` intento registrado (permitido o denegado); `400` cuerpo inválido o
campos no permitidos; `404` acceso inexistente; `429` demasiados intentos. El
límite es por IP y se configura con `CANJE_QR_RATE` (por defecto `10/minute`).

### Información del proyecto

`GET /api/info/` es público (no requiere JWT, y un token inválido no lo bloquea),
devuelve `200` y un objeto JSON sin paginación. Los valores se configuran en
`PROJECT_INFO` dentro de `config/settings.py`.

```json
{
  "autor": ["Benjamin Ocaranza"],
  "asignatura": "Programación Back End",
  "proyecto": "SmartConnect",
  "descripcion": "API RESTful para administrar terrenos, viviendas, personas y puntos de acceso…",
  "version": "1.0"
}
```

### Errores en JSON

Con `DEBUG=False` (producción), las rutas inexistentes no devuelven la página HTML
de Django: los `handler400`, `handler403`, `handler404` y `handler500` de
`config/urls.py` usan `smartconnect/errors.py` y responden JSON. Los objetos
inexistentes dentro de la API (por ejemplo `GET /api/personas/999999/`) también
devuelven `404` en JSON mediante DRF.

```json
{"detail": "Recurso no encontrado.", "status_code": 404, "path": "/ruta/que/no/existe/"}
```

Para probarlo localmente: en `.env` dejar `DEBUG=False` y una `SECRET_KEY`, ejecutar
`python manage.py runserver` y abrir `http://127.0.0.1:8000/no-existe/`.

### Historial de intentos

`/api/registros-acceso/` es de solo lectura para preservar el historial: los
registros se generan solo mediante las operaciones de acceso, nunca con
POST/PUT/PATCH/DELETE directos. Cada intento guarda la fecha y hora del
servidor, el acceso, el `medio` (`uid` o `movil`), el `resultado`
(`permitido` o `denegado`) y el `motivo`, que se completa en ambos casos. Para
UID se guarda también la credencial, el UID recibido y el lector; un UID
desconocido queda como intento denegado sin persona identificada. Un lector con
registros no se puede eliminar; debe desactivarse para conservar la referencia
histórica.

Residentes y trabajadores ven solo sus propios intentos; el administrador de
terreno ve los intentos de los terrenos que administra. Ser administrador de una
vivienda no concede acceso al historial completo del terreno. Los permisos se
aplican antes de filtrar, ordenar y paginar.

Filtros opcionales (combinables): `persona`, `terreno`, `acceso`, `medio`,
`resultado`, `desde` y `hasta` (fechas ISO 8601). Se eligieron porque
responden a las consultas del caso: quién intentó ingresar, por dónde, en qué
terreno, cuándo y con qué resultado. Ejemplo:
`GET /api/registros-acceso/?terreno=1&resultado=denegado&ordering=fecha_hora&page=2`.

### Operaciones de acceso

Ambas operaciones crean un intento y responden `201 Created` con resultado
`permitido` o `denegado`. Un acceso deshabilitado también se registra como
intento denegado. La falta de autenticación responde `401`, un cuerpo inválido
o con campos no permitidos `400`, un acceso inexistente `404` y un lector
asignado a otro acceso `403`; en esos casos no se crea un intento.

`POST /api/accesos/uid/` representa al lector RFID simulado. El lector se
autentica con los encabezados `X-Device-Id` (ID del dispositivo) y
`X-Device-Key` (su clave), y envía `{"acceso": 1, "uid": "RFID-DEMO-RESIDENTE"}`.
El lector debe estar activo y asignado a ese acceso. El UID identifica al
titular de la credencial; si la credencial está `bloqueada` o el titular no
tiene permiso, el intento queda denegado. Este endpoint no acepta JWT, así que
un residente no puede usar su token para enviar el UID de otra persona.

`POST /api/accesos/movil/` representa la app. Requiere
`Authorization: Bearer <access>` y recibe `{"acceso": 1}`; la persona se obtiene
de `request.user`, nunca de un ID enviado por el cliente. La cercanía a la
propiedad se simula con el campo opcional `proximidad_confirmada` (booleano,
`true` por defecto); enviar `false` registra un intento denegado por estar fuera
de rango. No comprueba una ubicación real. Una cuenta sin persona asociada recibe
`403`.

Para probarlo en Apidog, obtén un token con `POST /api/token/` (usuario
`demo_residente_autorizado`), consulta `GET /api/puntos-acceso/` para elegir el
ID de `Acceso demo 003` y envía `POST /api/accesos/movil/` con ese ID. Luego
revisa el intento con `GET /api/registros-acceso/`.

`POST /api/dispositivos-acceso/` está reservado a `staff` y crea un lector
asociado a un punto. La respuesta incluye su clave aleatoria una sola vez; la
base de datos almacena únicamente el hash. Si se pierde, staff puede rotarla
con `POST /api/dispositivos-acceso/{id}/rotar-clave/`; la clave anterior deja
de funcionar. No incluyas estas claves en el repositorio ni en logs.

Reglas de autorización iniciales: un vínculo con una vivienda permite usar los
puntos asociados a esa vivienda y los puntos comunes del mismo terreno; no
permite usar el punto privado de otra vivienda. Un trabajador necesita un
vínculo laboral activo y un permiso para ese punto. Los invitados sin cuenta
ingresan con una invitación QR (ver modelo `Invitacion`). La
persona que administra el terreno no recibe acceso físico automáticamente:
administrar el terreno y administrar vínculos de una vivienda son
responsabilidades distintas. Estas son reglas iniciales del proyecto y deben
revisarse con el docente.

Asignación de personas a viviendas: el administrador del terreno gestiona todos
los vínculos de las viviendas de su terreno. El propietario administrador de una
vivienda asigna, cambia o quita propietarios, arrendatarios y convivientes de esa
vivienda, pero no puede crear, ascender, degradar ni eliminar a un propietario
administrador (`403`): ese rol solo lo asigna o quita el administrador del
terreno.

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
asigna una vivienda debe pertenecer al mismo terreno. `activo` habilita o
deshabilita el punto y es `true` por defecto. La API responde `409
Conflict` cuando se intenta eliminar un terreno que aún tiene registros
relacionados.

Validaciones: nombres y apellidos de personas, nombres de terrenos, puntos de
acceso y lectores deben tener al menos 3 caracteres; el `estado` de una
credencial es `activa` o `bloqueada`; el `tipo` de vivienda es `casa` o
`departamento`; el `uid` es único y las relaciones deben existir. Los campos de
texto del dominio aceptan hasta 100 caracteres. Aplica las
migraciones con `python manage.py migrate`. Para crear una cuenta inicial con
permisos administrativos, ejecuta `python manage.py createsuperuser`.

## Paginación y ordenamiento

Todos los listados están paginados con 10 registros por página. Usa `?page=N`
para cambiar de página y `?page_size=M` para cambiar el tamaño (máximo 100). La
respuesta incluye `count`, `next`, `previous` y `results`. Las consultas de
detalle y las operaciones de acceso devuelven un objeto, sin paginación.

Ordena con `?ordering=campo` (ascendente) o `?ordering=-campo` (descendente).
Siempre se agrega el ID como desempate estable.

| Recurso | Campos para ordenar | Orden predeterminado |
| --- | --- | --- |
| `personas` | `id`, `nombre`, `apellido` | `id` |
| `terrenos` | `id`, `nombre`, `administrador` | `id` |
| `viviendas` | `id`, `identificador`, `tipo`, `terreno` | `id` |
| `puntos-acceso` | `id`, `nombre`, `tipo`, `terreno`, `activo` | `id` |
| `credenciales-rfid` | `id`, `uid`, `estado`, `titular` | `id` |
| `usuarios` | `id`, `cuenta__username`, `persona__nombre`, `persona__apellido` | `id` |
| `vinculos-vivienda` | `persona`, `vivienda`, `rol` | `persona`, `vivienda` |
| `vinculos-laborales` | `id`, `funcion`, `persona`, `terreno`, `activo` | `id` |
| `permisos-punto` | `vinculo_laboral`, `punto_acceso` | `vinculo_laboral`, `punto_acceso` |
| `dispositivos-acceso` | `id`, `nombre`, `punto_acceso`, `activo` | `id` |
| `registros-acceso` | `id`, `fecha_hora`, `resultado`, `medio`, `punto_acceso`, `persona` | `-fecha_hora`, `-id` |

## Semillas para la demostración

Con `DEBUG=True`, ejecuta `python manage.py seed_demo`. El comando crea de
manera idempotente 100 personas, terrenos, viviendas y puntos de acceso, además
de relaciones válidas, seis cuentas, invitaciones en cada estado e intentos
por UID, móvil y QR para las pruebas de la evaluación.
Ejecutarlo dos veces no duplica registros.

| Escenario | Usuario |
| --- | --- |
| Administrador de `Terreno demo 001` | `demo_admin_terreno` |
| Propietario administrador de `Vivienda demo 001` | `demo_propietario_admin` |
| Residente autorizado (arrendatario de `Vivienda demo 001`) | `demo_residente_autorizado` |
| Residente sin permiso para la puerta de `Vivienda demo 001` | `demo_residente_sin_permiso` |
| Trabajador autorizado sin vivienda | `demo_trabajador` |
| Operador de `Terreno demo 001` (consulta maestros, sin permisos de punto) | `demo_operador` |

`Terreno demo 001` concentra los escenarios:

| Acceso | Tipo | Quién puede ingresar |
| --- | --- | --- |
| `Acceso demo 001` | Portón vehicular común | Residentes del terreno y el trabajador |
| `Acceso demo 002` | Puerta peatonal común | Residentes del terreno |
| `Acceso demo 003` | Puerta privada de `Vivienda demo 001` | Propietario administrador y residente autorizado |
| `Acceso demo 004` | Puerta privada de `Vivienda demo 002` | Residente sin permiso (su vivienda) |

Credenciales RFID: `RFID-DEMO-RESIDENTE` (activa), `RFID-DEMO-BLOQUEADA`
(bloqueada, del residente autorizado), `RFID-DEMO-SIN-PERMISO` (activa) y
`RFID-DEMO-TRABAJADOR` (activa). Lectores: `Lector demo portón` en
`Acceso demo 001` y `Lector demo vivienda 001` en `Acceso demo 003`; consulta
sus IDs en `GET /api/dispositivos-acceso/` con una cuenta staff.

La contraseña local de las cuentas es `DemoSmartConnect2026!` y la clave local
de los lectores es `LectorDemoSmartConnect2026`. Son datos ficticios para
desarrollo local: no ejecutes la carga en producción ni uses estas credenciales
fuera de una base de datos de demostración.

La semilla también crea 26 intentos ficticios desde el 1 de diciembre de 2026
(UTC), con los tres medios:

- **Móvil (18):** el residente autorizado tiene 15 (10 permitidos y 5
  denegados); el residente sin permiso, uno denegado; el trabajador, uno
  permitido y otro denegado.
- **UID (4):** credencial activa del residente (permitido), credencial
  bloqueada (denegado), credencial del trabajador en el portón (permitido) y un
  UID desconocido sin persona (denegado).
- **QR (4):** canje permitido de una invitación, intento con una invitación
  revocada, intento con una vencida y un código desconocido sin invitación.

El residente autorizado ve 18 intentos propios (dos páginas de historial) y el
administrador del terreno ve los 26.

Invitaciones de `demo_propietario_admin` para `Acceso demo 003`:

| Invitado | Estado |
| --- | --- |
| `Invitado Utilizado Demo` | utilizada |
| `Invitado Revocado Demo` | revocada |
| `Invitado Vencido Demo` | vencida (emitida en el pasado, nunca canjeada) |
| `Invitado Vigente Demo` | vigente: emitida al sembrar y ajustada a 24 h por el administrador (queda en `/api/cambios-duracion/`) |

El comando imprime el `codigo_qr` de la invitación vigente para probar el canje
localmente. Ese código no se versiona ni debe aparecer en la colección de
Apidog; para la demostración conviene crear invitaciones nuevas con
`POST /api/invitaciones/`.

## Modelos del dominio

El modelo incluye personas, terrenos, viviendas y puntos de acceso; vínculos
de vivienda y laborales; permisos de punto; usuarios asociados a una cuenta
Django y una persona; credenciales RFID; dispositivos lectores; invitaciones
temporales con QR; la auditoría de cambios de duración; y registros de acceso. Los vínculos de vivienda y permisos de punto usan claves
primarias compuestas, como en el diagrama entidad–relación.

Las reglas de dominio validan que vivienda y punto de acceso pertenezcan al
mismo terreno, que un permiso corresponda a un vínculo laboral activo y a un
punto de su terreno, y que persona, credencial, lector e invitación sean
coherentes en un registro de acceso. Los roles de vivienda incluyen `conviviente` para
representar a quien vive allí sin ser propietario ni arrendatario. Los medios
son `uid`, `movil` o `qr`; los resultados de acceso tienen valores definidos y todo
intento guarda un motivo.

Al desactivar un vínculo laboral se conservan sus permisos existentes, pero no
autorizan solicitudes de acceso mientras el vínculo esté inactivo. Las nuevas
asignaciones a vínculos inactivos se rechazan. El `perfil` de un vínculo
laboral distingue al `trabajador` del `operador`. El operador, con un vínculo
activo, consulta en solo lectura los cuatro maestros de su terreno (personas
vinculadas al terreno, el terreno, sus viviendas y sus puntos de acceso); no
puede crearlos, editarlos ni eliminarlos (`403`) y no ve credenciales ni el
historial de otras personas. El acceso físico de ambos perfiles depende solo de
sus permisos por punto.

### Invitaciones temporales

`Invitacion` registra por separado al solicitante (una `Persona`) y al invitado
(`nombre_invitado`, sin cuenta), el acceso autorizado y un `codigo_qr` aleatorio
y único que funciona como credencial de un solo uso. Guarda la emisión
(`emitida_en`), la duración aplicada (`duracion_minutos`) y el vencimiento
(`vence_en = emitida_en + duracion_minutos`), además del estado `vigente`,
`utilizada` o `revocada` con su fecha y, si corresponde, quién la revocó.
"Vencida" no se guarda: se calcula comparando `vence_en` con la hora actual, de
modo que un ajuste de duración cambia el vencimiento del mismo QR sin
reactivar invitaciones utilizadas o revocadas.

Cada terreno tiene `duracion_invitacion_minutos` (30 por defecto). Las
duraciones válidas van de 1 a 1440 minutos (24 horas). Cambiar el valor del
terreno solo afecta a las invitaciones nuevas.

`CambioDuracionInvitacion` es la auditoría de esos cambios: registra el
alcance (`predeterminado` del terreno o una `invitacion` concreta), quién lo
hizo, cuándo y los valores anterior y nuevo.

Un intento QR guarda la invitación usada, de la que se obtienen el invitado y
el solicitante, pero nunca el código completo. Un código desconocido queda como
intento denegado sin persona ni invitación asociada.

### Diagramas

En la raíz del repositorio están el modelo entidad–relación
(`SmartConnect-ER.png`) y el modelo físico para MySQL
(`SmartConnect-Modelo-Fisico.png`), con tablas, tipos, nulos, claves y
restricciones CHECK y UNIQUE.

![Modelo entidad–relación](SmartConnect-ER.png)

![Modelo físico](SmartConnect-Modelo-Fisico.png)

### Diagrama entidad–relación en Mermaid

```mermaid
erDiagram
    PERSONA ||--o{ TERRENO : administra
    PERSONA ||--o{ VINCULO_VIVIENDA : vincula
    VIVIENDA ||--o{ VINCULO_VIVIENDA : relaciona
    TERRENO ||--o{ VIVIENDA : contiene
    TERRENO ||--o{ PUNTO_ACCESO : habilita
    VIVIENDA o|--o{ PUNTO_ACCESO : puede_tener
    PERSONA ||--o{ VINCULO_LABORAL : trabaja
    TERRENO ||--o{ VINCULO_LABORAL : emplea
    VINCULO_LABORAL ||--o{ PERMISO_PUNTO : recibe
    PUNTO_ACCESO ||--o{ PERMISO_PUNTO : autoriza
    PERSONA ||--o| USUARIO : tiene_cuenta
    PERSONA ||--o{ CREDENCIAL_RFID : posee
    PUNTO_ACCESO ||--o{ DISPOSITIVO_ACCESO : tiene_lector
    PUNTO_ACCESO ||--o{ REGISTRO_ACCESO : recibe_intentos
    PERSONA o|--o{ REGISTRO_ACCESO : realiza
    DISPOSITIVO_ACCESO o|--o{ REGISTRO_ACCESO : reporta
    CREDENCIAL_RFID o|--o{ REGISTRO_ACCESO : identifica
    PERSONA ||--o{ INVITACION : solicita
    PERSONA o|--o{ INVITACION : revoca
    PUNTO_ACCESO ||--o{ INVITACION : autoriza
    INVITACION o|--o{ REGISTRO_ACCESO : canjea
    TERRENO ||--o{ CAMBIO_DURACION_INVITACION : audita
    INVITACION o|--o{ CAMBIO_DURACION_INVITACION : ajusta
    PERSONA ||--o{ CAMBIO_DURACION_INVITACION : cambia

    PERSONA {
        int id PK
        string nombre
        string apellido
    }
    USUARIO {
        int id PK
        int cuenta_id FK
        int persona_id FK
    }
    TERRENO {
        int id PK
        string nombre
        int administrador_id FK
        int duracion_invitacion_minutos
    }
    VIVIENDA {
        int id PK
        int terreno_id FK
        string identificador
        string tipo
    }
    PUNTO_ACCESO {
        int id PK
        int terreno_id FK
        int vivienda_id FK
        string nombre
        string tipo
        string uso
        boolean activo
    }
    VINCULO_VIVIENDA {
        int persona_id PK
        int vivienda_id PK
        string rol
    }
    VINCULO_LABORAL {
        int id PK
        int persona_id FK
        int terreno_id FK
        string funcion
        string perfil
        boolean activo
    }
    PERMISO_PUNTO {
        int vinculo_laboral_id PK
        int punto_acceso_id PK
    }
    CREDENCIAL_RFID {
        int id PK
        int titular_id FK
        string uid UK
        string estado
    }
    DISPOSITIVO_ACCESO {
        int id PK
        int punto_acceso_id FK
        string nombre
        string clave_hash
        boolean activo
    }
    INVITACION {
        int id PK
        int solicitante_id FK
        string nombre_invitado
        int acceso_id FK
        string codigo_qr UK
        datetime emitida_en
        int duracion_minutos
        datetime vence_en
        string estado
        datetime utilizada_en
        datetime revocada_en
        int revocada_por_id FK
    }
    CAMBIO_DURACION_INVITACION {
        int id PK
        string alcance
        int terreno_id FK
        int invitacion_id FK
        int cambiado_por_id FK
        datetime fecha_hora
        int valor_anterior
        int valor_nuevo
    }
    REGISTRO_ACCESO {
        int id PK
        int punto_acceso_id FK
        datetime fecha_hora
        string medio
        string resultado
        int persona_id FK
        int credencial_id FK
        string uid_recibido
        int dispositivo_id FK
        int invitacion_id FK
        string motivo
    }
```

## Configuración de base de datos

Sin un archivo `.env`, el proyecto usa SQLite en `db.sqlite3`. Para conectarlo a
MySQL, copia `.env.example` como `.env` y completa `DB_NAME`, `DB_USER`,
`DB_PASSWORD`, `DB_HOST` y `DB_PORT`. El archivo `.env` está excluido de Git;
no subas credenciales ni claves reales al repositorio.

## Despliegue en AWS

La API está publicada en **`http://13.216.91.39`** (Elastic IP). Por acuerdo con
el docente se publica solo por HTTP, sin HTTPS.

| Componente | Uso |
| --- | --- |
| EC2 · Amazon Linux 2023 | Servidor de la aplicación |
| Elastic IP | IP pública fija (`13.216.91.39`) |
| Security Group | Entrada solo por 22 (SSH, IP del autor) y 80 (HTTP) |
| MariaDB 10.5 | Base de datos `smartconnect` en la misma instancia (puerto 3306 cerrado al exterior) |
| Gunicorn (systemd) | Ejecuta Django (`config.wsgi`) con 3 workers mediante un socket Unix |
| NGINX | Proxy inverso en el puerto 80 y entrega de `staticfiles/` |

Resumen de los pasos (el proyecto queda en `/var/www/smartconnect`):

1. Instalar `python3.14`, `python3.14-devel`, `nginx`, `git`, `gcc`,
   `mariadb105-devel` y `mariadb105-server`; crear la base de datos
   `smartconnect` (utf8mb4) y su usuario.
2. Clonar el repositorio, crear el entorno `venv` e instalar
   `requirements.txt`; Gunicorn se instala aparte con
   `pip install gunicorn` porque solo se usa en el servidor.
3. Crear el `.env` del servidor con `DEBUG=False`, una `SECRET_KEY` nueva,
   `ALLOWED_HOSTS` con la IP pública, los datos `DB_*` y `NUM_PROXIES=1`, con
   permisos `600`. `settings.py` no se edita en el servidor.
4. `python manage.py migrate`, `collectstatic --noinput`, `createsuperuser` y
   `DEBUG=True python manage.py seed_demo` (la semilla está bloqueada con
   `DEBUG=False`; la variable solo aplica a ese comando).
5. Servicio `gunicorn.service` en systemd y sitio de NGINX con
   `proxy_pass` al socket y `alias` a `staticfiles/`.

`python manage.py check --deploy` solo informa los avisos de HTTPS
(`SECURE_HSTS_SECONDS`, `SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`,
`CSRF_COOKIE_SECURE`), esperables porque el despliegue acordado es HTTP.

Para actualizar la instancia después de un merge en `main`:

```bash
cd /var/www/smartconnect
source venv/bin/activate
git pull origin main
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
sudo systemctl restart gunicorn
```

Comprobaciones rápidas desde cualquier equipo:

```bash
curl http://13.216.91.39/api/info/            # 200, información del proyecto
curl -i http://13.216.91.39/no-existe/        # 404 en JSON (handler404, DEBUG=False)
curl -i http://13.216.91.39/api/personas/     # 401 sin JWT
```
