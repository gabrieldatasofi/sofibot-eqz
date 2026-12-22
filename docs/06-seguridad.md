# 06 · Seguridad

## Qué puede y qué no puede hacer Sofibot

| Puede | No puede |
|---|---|
| Leer las tablas y vistas del esquema Gold | Leer otros esquemas o bases de datos |
| Leer la estructura (catálogo) de ese esquema | Insertar, modificar o borrar datos |
| Escribir los informes generados en `output/` | Crear o modificar tablas, vistas, usuarios o permisos |

La garantía es el **permiso del login** (`GRANT SELECT ON SCHEMA::gold`), no el código de
Sofibot: aunque un informe intentara escribir, SQL Server lo rechazaría. `sofibot check`
avisa si el login configurado tiene más permisos de los necesarios.

Además, Sofibot:

- abre la conexión en modo lectura (`ApplicationIntent=ReadOnly`, que usa una réplica de
  lectura si existe en un grupo de disponibilidad);
- cifra la conexión y comprueba el certificado del servidor (`SQLSERVER_ENCRYPT=yes`);
- limita el tiempo de cada consulta (`SQLSERVER_QUERY_TIMEOUT`);
- usa consultas parametrizadas;
- se ejecuta en Docker con un usuario sin privilegios (no root).

## Credenciales

- La contraseña del login solo está en `.env`, en el servidor de Sofibot. Permisos
  `chmod 600 .env`. No se guarda en git ni en la imagen Docker (`.dockerignore` la excluye).
  Si un administrador la escribe en Administración → Conexión a SQL Server, queda en
  `ajustes/sqlserver.json`, **cifrada** (permisos 600, fuera de git, montada solo en el portal: el
  servicio de consultas no la ve). La página nunca la vuelve a mostrar y el registro de administración solo
  guarda qué campos cambiaron. Quien prefiera tenerla fuera de la carpeta
  la deja en `/etc/sofibot/secretos.env` y no la escribe en el portal.
- El secreto de cliente de Entra ID sigue la misma regla: en `.env` o, escrito en Administración →
  Microsoft Entra ID, **cifrado** en `ajustes/portal.json` (permisos 600, fuera de git, solo el portal). Nunca
  se vuelve a mostrar y el registro de administración solo guarda qué campos cambiaron.
- **Cómo se cifran** (`sealed.py`): con Fernet (AES-128 y HMAC-SHA256) y una clave propia de cada
  instalación, que el portal genera en `acceso/.clave-ajustes` (permisos 600, fuera de git). Lo que
  guardó sin cifrar una versión anterior se cifra solo al arrancar; las copias de seguridad antiguas
  de `ajustes/` siguen teniendo la contraseña legible: borradlas o cambiad la contraseña.
  - Protege si alguien obtiene solo `ajustes/` (una copia, un envío por error). **No** protege de
    quien pueda leer también `acceso/` en el servidor: el portal necesita la clave para conectarse.
    Por eso el login debe seguir siendo de solo lectura sobre Gold.
  - Guardad las copias de `ajustes/` y de `acceso/` en sitios distintos. Si se pierde la clave, no
    se recupera nada: se vuelven a escribir la contraseña y el secreto en Administración.
- `SOFIBOT_ADMIN_TOKEN` y `SOFIBOT_VIEWER_PASSWORD` se generan aleatoriamente y se rotan
  si alguien que los conocía deja de necesitarlos.
- `ENTRA_CLIENT_SECRET` (inicio de sesión con Entra ID) solo está en `.env`, caduca y se
  renueva en Entra ID ([09 · Inicio de sesión con Entra ID](09-inicio-sesion-entra.md)).
- `SOFIBOT_LOCAL_SECRET` (tokens de las cuentas locales y del MCP del portal) va en `.env` y
  `.env.consultas` con el mismo valor; si se deja vacía, el portal genera una en
  `acceso/.clave-tokens` (permisos 600, fuera de git) y el servicio de consultas la lee de ahí. Quien lo conozca puede fabricar tokens para cualquier cuenta local: se trata
  como `SOFIBOT_ADMIN_TOKEN`. Cambiarlo anula todos los tokens de las cuentas locales.

## Usuarios del portal

Con `SOFIBOT_AUTH=entra`:

- cada persona entra con su cuenta de la empresa, con la MFA y el acceso condicional que
  tenga configurados Entra ID;
- Entra ID valida quién inicia sesión (y, si se exige asignación, solo deja entrar a las
  personas o grupos asignados);
- Sofibot decide qué puede hacer cada persona: sus roles están en `acceso/usuarios.json` y
  se dan desde **Administración → Usuarios**, con registro de cada cambio; quien no está ahí
  no ve nada;
- los permisos se dan por **tabla Gold** (`acceso/permisos.json`): cada persona solo ve
  los informes cuyas tablas tiene todas permitidas. Lo que no está permitido no se ve, ni en
  el portal ni por su dirección directa;
- cada informe declara en su `report.json` las tablas que lee, y el build falla si una
  consulta lee otra tabla Gold. Es una comprobación contra errores; la garantía final sigue
  siendo la revisión del código del informe por una persona. También pasa por ella lo que se escribe
  directamente en `reports/`: no se genera hasta que un revisor lo publica. Es un control del proceso, no una
  barrera contra quien administra el servidor, que puede escribir en esas carpetas;
- cada inicio de sesión queda en el log con el correo y los roles.

Un informe se genera una vez y todos los que tienen acceso ven los mismos datos: no se
filtra por usuario dentro de un informe.

### Cuentas locales

Las cuentas locales ([09 · Cuentas locales](09-inicio-sesion-entra.md#cuentas-locales-sin-entra-id))
entran con usuario y contraseña, **sin la MFA ni el acceso condicional de Entra ID**. Son el
acceso de emergencia que no depende de Microsoft, y por eso mismo hay que cuidarlas:

- pocas: normalmente una, `sofibot.admin`, y solo con los roles que necesite. Las de **acceso
  total** (todos los roles y `*`, como la creada en el primer arranque o sin `--roles`) ven todas
  las tablas Gold del cliente sin depender de Lectura de tablas; en Administración llevan la
  etiqueta *acceso total* ([09 · Cuentas de acceso total](09-inicio-sesion-entra.md#cuentas-de-acceso-total));
- mejor con TOTP (`sofibot local-account add sofibot.admin --totp --generate`): además de la
  contraseña piden el código de una aplicación de autenticación del móvil, así que una
  contraseña filtrada no basta. Con `SOFIBOT_LOCAL_ACCOUNTS=totp` solo entran estas. Su secreto
  está en `acceso/cuentas-totp.json`, que nunca va en git ni en el paquete y se protege como
  `.env`. Cualquier administrador de Sofibot puede crear estas cuentas desde el portal
  (queda en *Cambios de administración*): si no confiáis en todos los administradores,
  desactivadlo con `SOFIBOT_LOCAL_ACCOUNTS_WEB=0`. El administrador solo ve una contraseña temporal,
  que caduca a los 7 días; el QR lo ve únicamente la persona al activar su cuenta. Quien
  intercepte la contraseña temporal antes podría activarla: dadla por un canal distinto del
  usuario y comprobad en la lista que la cuenta queda *activada*;
- contraseña aleatoria (`--generate`), guardada en el gestor de contraseñas de la empresa y
  conocida por pocas personas; cambiarla (`sofibot local-account passwd`) cuando alguien que
  la conocía deja de necesitarla. Ni el repositorio ni el paquete de instalación traen cuentas
  creadas. Las instalaciones anteriores pueden conservar la cuenta de pruebas `supersofi`:
  cambiad su contraseña en el servidor o borradla;
- Sofibot solo guarda el *hash* de la contraseña (scrypt), cada código TOTP sirve una sola vez,
  bloquea temporalmente tras 5 fallos (contraseñas o códigos) en 15 minutos y
  registra en el log cada entrada, cada fallo y cada token emitido;
- sus tokens personales (para Claude o Codex) caducan (`SOFIBOT_LOCAL_TOKEN_DAYS`) y se anulan
  al cambiar la contraseña o con `sofibot local-account revoke`;
- si la empresa no quiere ningún acceso fuera de Entra ID, basta con no crear cuentas locales
  (o borrarlas con `sofibot local-account remove`): sin cuentas, el formulario no aparece.
- Si el login se ve comprometido: cambiar la contraseña con `sql/crear-login-lectura.sql`
  (es re-ejecutable) y actualizar `.env`.

## Consultas de datos

La funcionalidad 2 ([11 · Consultas](11-consultas.md)) devuelve datos al momento a las
personas con el rol `Sofibot.Consultas`, solo de las tablas de sus roles. Es un camino
separado de los informes: su propio contenedor, su propio fichero de configuración
(`.env.consultas`) y su propio login de SQL Server, también de solo lectura.

- No acepta SQL: solo medidas y dimensiones del catálogo (`reports/catalogo.json`), y
  todos los valores van como parámetros.
- Tiene límites de filas, de tiempo y de consultas por minuto.
- Registra cada consulta y cada pregunta con el usuario, **nunca los valores devueltos**.
- **La IA del usuario sí ve datos.** Con el conector MCP de consultas, la IA que use cada
  persona (Claude o Codex) recibe los resultados de sus consultas, que llegan a su
  proveedor. Usadla solo con la cuenta de IA que la empresa autorice (por ejemplo, un plan
  de empresa sin entrenamiento con vuestros datos) y dad el rol `Sofibot.Consultas` solo a
  quien lo necesite.
- Esto no cambia las reglas de los asistentes de IA que escriben informes o programan
  Sofibot: siguen sin ver datos (`AGENTS.md`).

## Datos

- Los informes generados (`output/`) contienen datos de negocio: el acceso al portal debe
  restringirse (ver [05 · Operación](05-operacion.md), "Inicio de sesión") y, fuera del
  propio servidor, ir cifrado con HTTPS (ver [08 · Acceso desde la red con HTTPS](08-acceso-https.md)).
- Los Excel descargados quedan fuera del control de Sofibot: aplicar vuestra política de
  clasificación de información.
- Los informes solo leen las tablas Gold: no deberían contener datos personales salvo que
  estén en esas tablas. Revisar las tablas Gold con esa perspectiva.

## Asistentes de IA

### Qué protege cada capa

Las políticas de cada funcionalidad **no dependen de que el asistente lea ninguna
instrucción**: las aplica el servidor de Sofibot o SQL Server.

| Capa | Protección |
|---|---|
| Funcionalidad 1, informes: la API no tiene ninguna ruta que devuelva datos; solo esquema y borradores de las tablas del rol del usuario; la vista previa y la publicación las hace un revisor | **Bloqueo real** en el servidor |
| Funcionalidad 2, consultas: solo medidas y dimensiones del catálogo (no acepta SQL), tablas del rol del usuario, máximo de filas y de consultas por minuto, registro de cada consulta | **Bloqueo real** en el servidor |
| Base de datos: un login por funcionalidad, que solo lee las tablas Gold o las del catálogo | **Bloqueo real** en SQL Server |
| Carpeta de instalación con **Claude Code**: `.claude/settings.json` le impide leer `.env` y los datos y ejecutar `sqlcmd`, `docker compose run`, `docker exec`… | **Bloqueo real** en Claude Code |
| Carpeta de instalación con **Codex** u otros asistentes: `AGENTS.md` e `INSTALAR-CON-IA.md` | **Instrucción**: suelen seguirla, pero no es una barrera |
| Servidor Linux de producción con las contraseñas en `/etc/sofibot` (solo root), las carpetas de datos solo para el contenedor y Docker solo con `sudo` | **Bloqueo real** del sistema operativo, con cualquier asistente |
| Siempre: lo que toca contraseñas o la base lo ejecuta una persona | Procedimiento |

Las instrucciones de los conectores (qué conector usar, preguntar si hay duda) son solo
texto para el asistente; aunque las ignorase, no podría saltarse las tres primeras capas.

**El punto débil es la carpeta de instalación.** Ahí el asistente no pasa por Sofibot: trabaja
con los permisos de quien lo usa, que tiene `.env` y Docker. Sin reglas podría leer la
contraseña y consultar la base por fuera de Sofibot, sin permisos por usuario, sin registro
y enviando los datos a su proveedor. Por eso el paquete de instalación trae `AGENTS.md`,
`CLAUDE.md`, `.claude/settings.json` e `INSTALAR-CON-IA.md`
([00 · Instalación con imagen](00-instalacion-con-imagen.md#asistentes-de-ia-y-esta-carpeta)).
Para consultar datos con IA, la vía es el conector *Sofibot consultas*.

### Recomendación de Datasofi para el servidor de producción

1. **No uséis asistentes de IA (Claude Code, Codex, Copilot…) en el servidor de producción.**
   Si alguien de sistemas quiere ayuda de una IA para instalar o resolver un problema, que la
   use en su PC y le pegue solo los comandos y los mensajes de error, nunca contraseñas ni
   resultados con datos.
2. **Usad solo la cuenta de empresa** de Claude u OpenAI que hayáis aprobado, nunca una
   personal: con una cuenta personal, el proveedor puede guardar las conversaciones o usarlas
   para entrenar sus modelos, según su configuración.
3. **Convertidlo en una barrera técnica** en Linux: contraseñas en `/etc/sofibot` (solo root),
   carpetas de datos solo para el contenedor y Docker solo con `sudo`
   ([00 · Instalación con imagen](00-instalacion-con-imagen.md#producción-en-linux-secretos-fuera-de-la-carpeta)).
   Así, aunque alguien abra un asistente con su usuario, este no llega ni a las contraseñas,
   ni a los datos, ni a Docker. Estar en el grupo `docker` equivale a ser administrador del
   servidor: en producción, nadie de uso diario debería estar en él.

**Si ocurre** (un asistente ha leído `.env` o ha consultado la base por fuera de Sofibot):
cambiad la contraseña del login afectado (y los tokens que hubiera en el fichero), revisad
qué se envió en la conversación y avisad al responsable de protección de datos para que
valore si hay datos personales afectados.

### Asistentes que escriben informes

Si se usan asistentes de IA (Claude Code, Copilot, Codex…) para escribir informes:

- El asistente trabaja **solo con la estructura** (`reports/gold_schema.json`), que no
  contiene datos.
- También recibe la guía de estilo de la empresa y las notas personales del autor
  (la plantilla en uso de Administración → Estilo de los informes; Tu perfil). Las escriben personas y no deben
  llevar datos de la base de datos.
- El asistente **no** recibe credenciales de SQL Server ni ejecuta builds contra los datos
  reales: el build lo lanza una persona, que revisa el resultado.
- No se pegan en el asistente resultados, capturas ni Excel con datos reales.
- Si el asistente trabaja a través de la API de informes ([10 · API](10-api-informes.md)),
  actúa con la cuenta del autor (rol `Sofibot.Autor`): recibe solo el esquema de sus tablas
  y escribe borradores que no se ejecutan. Solo un revisor (rol `Sofibot.Revisor`) los
  ejecuta en una vista previa y los publica, y todo queda registrado con quién lo hizo.

Estas reglas están en `AGENTS.md` y en la skill `.claude/skills/nuevo-informe`, que los
asistentes leen automáticamente. Como control técnico adicional, el proyecto incluye
`.claude/settings.json`, que impide a Claude Code leer `.env`, `output/` y ficheros de datos
y ejecutar `sofibot build`, `sofibot check` o `sqlcmd` (ver
[07 · Informes con IA](07-informes-con-ia.md#reglas-de-seguridad-para-claude-code)).
