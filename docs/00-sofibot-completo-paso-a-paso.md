# 00 · Sofibot completo paso a paso: HTTPS, Entra ID, informes con IA y consultas

Continuación de [00 · Instalación con imagen publicada](00-instalacion-con-imagen.md) o de
[00 · Instalación paso a paso en Debian](00-instalacion-debian-paso-a-paso.md). Con cualquiera
de las dos queda Sofibot funcionando con el portal de informes. Esta guía añade todo lo demás:

- acceso desde la red con **HTTPS**;
- inicio de sesión de cada persona con su cuenta de **Microsoft Entra ID**;
- **funcionalidad 1**: crear informes con un asistente de IA (Claude o Codex) que nunca ve los datos;
- **funcionalidad 2**: consultar datos desde el portal o con la IA de cada persona;
- la página de **administración**, con los usuarios y sus roles, los permisos por tabla y la
  documentación técnica.

Tiempo aproximado: 1 hora de trabajo, más lo que tarden el administrador de Entra ID
(parte B) y el DBA (paso D1).

> En los bloques de comandos, copia las líneas tal cual. Lo que va entre `< >` lo
> sustituyes tú (sin los `< >`). Todos los comandos del servidor se lanzan desde
> `/opt/sofibot`.

> **Linux para producción, Windows para probar.** Para el uso diario se recomienda un
> servidor Linux. Un PC con Windows y Docker Desktop sirve para probar, pero no como
> servidor: se apaga o se suspende, y Docker no arranca hasta que alguien inicia sesión.
> Docker Desktop tampoco está soportado en Windows Server. Además, Docker Desktop solo es
> gratuito para empresas pequeñas (hoy, menos de 250 empleados y menos de 10 millones de
> facturación anual); las demás necesitan una suscripción de pago: revisad las condiciones
> de Docker antes de usarlo.

**Si lo probáis en Windows**, los comandos `docker compose …` son idénticos (en PowerShell,
desde la carpeta de Sofibot). Solo cambian estos:

| En la guía (Linux) | En Windows (PowerShell) |
|---|---|
| `cd /opt/sofibot` | `cd C:\sofibot` (o la carpeta donde lo instalasteis) |
| `nano .env` | `notepad .env` |
| `cp .env.consultas.example .env.consultas` | Igual: `cp` también funciona en PowerShell |
| `mkdir -p consultas` | `mkdir consultas` |
| `chmod 600 .env.consultas` | No hace falta: se protege con los permisos de la carpeta |
| `sudo chown …` (dueño de las carpetas) | No hace falta |
| `ping informes.empresa.local` | Igual |

---

## Quién hace qué

| Parte | Quién | Qué |
|---|---|---|
| A · HTTPS | Sistemas | Nombre en el DNS, certificado y proxy |
| B · Entra ID | Administrador de Entra ID | Registrar la aplicación (solo el inicio de sesión): una checklist |
| C · Inicio de sesión e informes con IA | Sistemas | Configurar `.env`, nombrar al primer administrador y probar |
| D · Consultas | DBA y sistemas, con Datasofi | Segundo login, catálogo y servicio de consultas |
| E · Permisos y usuarios | Administrador de Sofibot | Permisos de lectura, sus tablas y los roles de cada persona, desde el portal |

## Antes de empezar: qué necesitas

| Qué | Para qué | Quién te lo da |
|---|---|---|
| Sofibot instalado y arrancado (con imagen publicada, o con la guía de Debian pasos 1 a 12) | La base | — |
| Un nombre para el portal, por ejemplo `informes.empresa.local` | HTTPS y Entra ID | Sistemas / DNS |
| Un certificado para ese nombre (o usar la autoridad propia de Caddy) | HTTPS | Sistemas |
| Que el servidor salga a internet por HTTPS hacia `login.microsoftonline.com` | Entra ID | Sistemas / redes |
| Un administrador de Entra ID (rol *Administrador de aplicaciones* o superior) | Parte B | Sistemas |
| La lista de perfiles de acceso a datos (por ejemplo *Dirección*, *Ventas*, *Finanzas*) y qué tablas Gold ve cada uno | Permisos | Negocio / responsable de datos |

---

# Parte A · Acceso con HTTPS (sistemas)

Entra ID exige HTTPS. Resumen de [08 · Acceso desde la red con HTTPS](08-acceso-https.md),
que tiene el detalle de cada opción de certificado.

## Paso A1 · Nombre en el DNS

Da de alta en el DNS interno un nombre que apunte a la IP del servidor, por ejemplo
`informes.empresa.local`.

✅ **Bien si**, desde tu PC, `ping informes.empresa.local` responde con la IP del servidor.

## Paso A2 · Certificado y proxy

```bash
cd /opt/sofibot
nano .env
```

Añade (o cambia) estas líneas:

```ini
COMPOSE_PROFILES=https
SOFIBOT_DOMAIN=informes.empresa.local
# Autoridad propia de Caddy (internal) o certificado corporativo en caddy/certs/:
SOFIBOT_TLS=internal
```

Con certificado corporativo: copia `cert.pem` y `key.pem` a `caddy/certs/` y pon
`SOFIBOT_TLS="/certs/cert.pem /certs/key.pem"`. Guarda (`Ctrl+O`, `Enter`, `Ctrl+X`) y:

```bash
docker compose up -d
```

✅ **Bien si** `https://informes.empresa.local` abre el portal desde tu PC (con `internal`,
antes hay que instalar en los PCs la autoridad de Caddy: [08 · HTTPS](08-acceso-https.md), opción B).

❌ **Si no**: `docker compose logs proxy --tail 30` y [08 · HTTPS](08-acceso-https.md#problemas-frecuentes).

---

# Parte B · Checklist para el administrador de Entra ID

En el [centro de administración de Microsoft Entra](https://entra.microsoft.com), con un
usuario con rol *Administrador de aplicaciones* o superior. Sustituye
`informes.empresa.local` por el nombre del paso A1. Detalle de cada pantalla:
[09 · Inicio de sesión con Entra ID](09-inicio-sesion-entra.md).

Entra ID solo valida el inicio de sesión: **no hay que crear roles de aplicación**. Los
roles de cada persona se dan después en Sofibot (parte E).

**1. Registrar la aplicación** · *Identidad → Aplicaciones → Registros de aplicaciones → Nuevo registro*

- [ ] Nombre: `Sofibot` (o el que prefiráis).
- [ ] Tipos de cuenta: **Solo las cuentas de este directorio organizativo**.
- [ ] URI de redirección: plataforma **Web**, `https://informes.empresa.local/auth/callback`.
- [ ] Anotar el **Id. de aplicación (cliente)** y el **Id. de directorio (inquilino)**.

**2. Secreto de cliente** · *Certificados y secretos → Nuevo secreto de cliente*

- [ ] Descripción `Servidor Sofibot`, caducidad según vuestra política (por ejemplo 12 meses).
- [ ] Copiar el **Valor** (no el Id.): solo se muestra una vez.
- [ ] Apuntar la fecha de caducidad en un calendario: cuando caduca, nadie puede entrar.

**3. Exponer la API** · *Exponer una API*

- [ ] **Agregar** el URI de id. de aplicación: dejar el que propone, `api://<id. de cliente>`.
- [ ] **Agregar un ámbito**: nombre `access_as_user`, consentimiento *Administradores y
      usuarios*, nombre para mostrar *Usar Sofibot en nombre del usuario*, estado *Habilitado*.

**4. Cliente público (conectores de Claude y Codex)** · *Autenticación*

- [ ] *Agregar una plataforma → Aplicaciones móviles y de escritorio* con la URI
      personalizada `http://localhost` (sin marcar las sugeridas).
- [ ] *Configuración avanzada → Permitir flujos de clientes públicos: Sí → Guardar*.

**5. Permisos y consentimiento** · *Permisos de API*

- [ ] *Agregar un permiso → Mis API → Sofibot → access_as_user*.
- [ ] **Conceder consentimiento de administrador**. Las filas pasan a "Concedido".

**6. Opcional: quién puede iniciar sesión** · *Identidad → Aplicaciones → Aplicaciones empresariales → Sofibot*

Sin este paso puede iniciar sesión cualquiera del directorio, pero no ve nada hasta que un
administrador de Sofibot le da roles. Para limitarlo:

- [ ] *Propiedades → ¿Se requiere asignación?: Sí → Guardar*.
- [ ] *Usuarios y grupos → Agregar*: el **grupo** (o las personas) que usará Sofibot, sin rol
      ("Acceso predeterminado").

**7. Entregar a quien administra el servidor de Sofibot**

- [ ] Id. de inquilino e id. de cliente.
- [ ] El valor del secreto, por un canal seguro (gestor de contraseñas), **nunca por correo**.

---

# Parte C · Inicio de sesión e informes con IA (sistemas)

## Paso C1 · Configurar `.env`

```bash
cd /opt/sofibot
nano .env
```

```ini
SOFIBOT_AUTH=entra
SOFIBOT_PUBLIC_URL=https://informes.empresa.local
ENTRA_TENANT_ID=<Id. de directorio (inquilino)>
ENTRA_CLIENT_ID=<Id. de aplicación (cliente)>
ENTRA_CLIENT_SECRET=<valor del secreto>
# Funcionalidad 1: la API de informes con la cuenta de cada autor.
SOFIBOT_CODE_API=entra
```

`SOFIBOT_PUBLIC_URL` debe coincidir con la URI de redirección del paso B1, sin `/auth/callback`.
Si la salida a internet pasa por un proxy: `HTTPS_PROXY=http://<proxy>:<puerto>`.

## Paso C2 · Arrancar y entrar

```bash
docker compose up -d
docker compose logs sofibot --tail 20
```

✅ **Bien si** el log dice `Portal sign-in: entra`, y al abrir
`https://informes.empresa.local`:

1. sale la portada con **Iniciar sesión con Microsoft**;
2. tras entrar, la página **Explorar** muestra tu nombre arriba;
3. con `Sofibot.Admin`, el menú tiene **Administración**.

❌ **Si no**:
- No aparece el botón de Microsoft y el log dice `SOFIBOT_AUTH=entra but Entra ID is not configured yet (...)`
  → falta una variable del paso C1 (la lista entre paréntesis). Mientras tanto solo entran las cuentas
  locales, y Administración → Pendiente de configurar lo muestra.
- Usuario y contraseña correctos, pero vuelve a la página de entrada → se ha abierto por `http://` desde
  otro equipo: abrirlo por `https://`.
- Microsoft muestra un código `AADSTS…` → tabla de [problemas frecuentes](#problemas-frecuentes).

Todavía no verás nada más: nadie tiene roles (paso C3).

## Paso C3 · Nombrar al primer administrador

Con el **correo de Microsoft** de quien va a administrar Sofibot (el que usa para iniciar
sesión):

```bash
docker compose run --rm sofibot sofibot users add <correo> Sofibot.Admin
```

✅ **Bien si** el comando lista ese correo con `Sofibot.Admin` y, al recargar el portal con
esa persona, el menú tiene **Administración** (no hace falta volver a iniciar sesión).

El resto de personas y roles se gestionan desde el portal (parte E). Este comando solo hace
falta para el primero, o si alguna vez nadie queda con `Sofibot.Admin`.

Si ya creasteis el primer administrador en la pantalla **Bienvenido a Sofibot**
([09 · Primer arranque](09-inicio-sesion-entra.md#primer-arranque-el-administrador-desde-el-navegador)), este paso está hecho.

**Recomendado: administrador de emergencia.** Una cuenta local entra con usuario y contraseña,
sin pasar por Microsoft, por si un día falla Entra ID. Con `--totp`, además pide el código de
una aplicación de autenticación del móvil:

```bash
docker compose run --rm sofibot sofibot local-account add sofibot.admin --totp --generate
```

Muestra la contraseña **una sola vez**: guardadla en el gestor de contraseñas de la empresa.
Después muestra un código QR: escaneadlo con la aplicación del móvil y escribid el código que
aparece. Desde ese momento, la página de entrada ofrece también usuario y contraseña.
Sin `--roles`, es una cuenta de **acceso total**: todos los roles y todas las tablas Gold, sin
esperar a configurar Lectura de tablas ([09 · Cuentas de acceso total](09-inicio-sesion-entra.md#cuentas-de-acceso-total)). Detalle y
precauciones: [09 · Cuentas locales](09-inicio-sesion-entra.md#cuentas-locales-sin-entra-id).

---

# Parte D · Consultas de datos (DBA, sistemas y Datasofi)

La funcionalidad 2 corre en su propio contenedor, con su propia configuración y su propio
login de SQL Server. Detalle: [11 · Consultas de datos](11-consultas.md).

## Paso D1 · Segundo login de solo lectura (lo hace el DBA)

El DBA ejecuta otra vez `sql/crear-login-lectura.sql`, cambiando arriba
`@login = N'sofibot_consultas'` y con **otra** contraseña. Te pasa la contraseña por un canal seguro.

## Paso D2 · Configuración propia: `.env.consultas`

```bash
cd /opt/sofibot
cp .env.consultas.example .env.consultas
chmod 600 .env.consultas
nano .env.consultas
```

Rellena: `SQLSERVER_HOST`, `SQLSERVER_PORT`, `SQLSERVER_DATABASE` (los mismos que en `.env`),
`SQLSERVER_PASSWORD` (la del paso D1), y `ENTRA_TENANT_ID` y `ENTRA_CLIENT_ID` (los mismos
que en `.env`; aquí no va el secreto). Deja `SOFIBOT_QUERY_ENABLED=1`.

## Paso D3 · El catálogo: `reports/catalogo.json`

Dice qué se puede preguntar a cada tabla: medidas (ventas, margen…) y dimensiones (mes,
tienda…). **Datasofi lo prepara** a partir del esquema de vuestras tablas (sin ver datos) y
lo revisa con alguien que conozca los datos. Una vez copiado en `reports/`, comprobarlo:

```bash
docker compose run --rm sofibot sofibot catalog
```

✅ **Bien si** lista las tablas con sus medidas y dimensiones y no muestra `ERROR`.

## Paso D4 · Activar el servicio

```bash
mkdir -p consultas
nano .env
```

En `.env`, cambia `COMPOSE_PROFILES` y añade la dirección interna del servicio:

```ini
COMPOSE_PROFILES=https,consultas
SOFIBOT_QUERY_URL=http://consultas:8080
```

```bash
docker compose up -d
docker compose ps
```

✅ **Bien si** `docker compose ps` muestra `consultas` en estado `running (healthy)` y, en el
portal, **Administración → Funcionalidad 2** dice *Servicio de consultas: Responde* y el
catálogo sin problemas.

❌ **Si no**: `docker compose logs consultas --tail 30`. Si dice `Permission denied` en
`/app/consultas`, la carpeta `consultas/` no es del mismo usuario que `reports/`
(`SOFIBOT_UID` en `.env`): `sudo chown $(id -u):$(id -g) consultas`.

Para que la página **Consultas** funcione, cada persona debe **cerrar sesión y volver a
entrar** una vez después de este paso.

---

# Parte E · Permisos y usuarios (administrador de Sofibot)

Todo se hace en el portal, con `Sofibot.Admin`. Primero los permisos de lectura y sus tablas;
después las personas. Los cambios se aplican al momento, sin reiniciar ni volver a iniciar
sesión, y quedan registrados con tu correo. Detalle: [09 · Entra ID](09-inicio-sesion-entra.md#9-permisos-de-lectura-de-tablas-y-usuarios).

## Paso E1 · Permisos de lectura: qué tablas ve cada uno

**Administración → Lectura de tablas**.

- Una fila por perfil de acceso a datos: escribe su nombre en "Nuevo permiso" (sin
  espacios ni acentos: `Direccion`, `Ventas`, `Tiendas`…) y marca sus tablas Gold (o
  *Todas*). Guardar. Repetir con cada permiso.
- La última columna muestra qué informes verá quien lo tenga.

## Paso E2 · Usuarios y sus permisos

**Administración → Usuarios**.

- Una fila por persona: escribe su **correo de Microsoft** en la última fila y marca sus
  permisos. Guardar. Repetir con cada persona.
- Permisos de funcionalidad (qué puede hacer): *Crear informes*, *Revisar informes* (y publicarlos),
  *Consultar datos con IA* y *Administrar Sofibot* (esta administración).
- Permisos de lectura de tablas (qué ve): los del paso E1. Todos necesitan al menos uno para ver algo.
- Añade también tus propios permisos de lectura si vas a ver informes.

| Perfil típico | Permisos |
|---|---|
| Solo ve informes | un permiso de lectura |
| Consulta datos con su IA | *Consultar datos con IA* + uno de lectura |
| Escribe informes con su IA | *Crear informes* + uno de lectura |
| Revisa y publica informes | *Revisar informes* + uno de lectura |
| Administra Sofibot | *Administrar Sofibot* (+ uno de lectura) |

✅ **Bien si** una persona con un permiso de lectura entra y ve en **Informes** solo los informes
de sus tablas.

## Paso E3 · Comprobar la parte técnica

En **Administración**:

- [ ] *SQL Server*: **Comprobar la conexión** → correcta y *Login de solo lectura: Sí*.
- [ ] *Tablas Gold leídas*: si falta la lista o está antigua, **Volver a leer las tablas Gold**.
- [ ] *Entra ID*: *Claves públicas de Entra ID: Accesibles*.
- [ ] *Funcionalidad 1*: *API de informes: entra*.
- [ ] *Funcionalidad 2*: *Servicio de consultas: Responde*.

## Paso E4 · Conectar Claude o Codex (cada persona, una vez)

Para autores (`Sofibot.Autor`) y para quien consulte con su IA (`Sofibot.Consultas`).
Cada persona necesita tener instalada su IA (Claude Desktop, Claude Code o Codex; la
página **Conectar tu IA** enlaza a sus instalaciones). Después, en esa página:

1. **Descargar el conector de Sofibot** (`sofibot-conectar.zip`) y extraerlo.
2. Doble clic en `sofibot-mcp.exe`. Si Windows avisa (SmartScreen): *Más información →
   Ejecutar de todas formas*.
3. El conector explica lo que va a hacer (con **D** se ve el detalle), pide iniciar sesión
   con Microsoft, comprueba los roles y configura solo las IAs que encuentre, guardando
   una copia de cada fichero que cambia.
4. Cerrar y volver a abrir la IA.

No hace falta Python ni permisos de administrador. La página también tiene la configuración
manual, con dónde está el fichero de cada IA, para quien la prefiera.

Si el certificado del portal es de la autoridad de Caddy o de una CA interna, añadid a la
configuración del conector `SOFIBOT_CA_BUNDLE` con la ruta del certificado de esa autoridad
en el PC.

> Los datos que consulta la IA llegan a su proveedor. Usad solo las cuentas de IA que la
> empresa haya autorizado ([06 · Seguridad](06-seguridad.md)).

---

## Comprobación final

| Prueba | Resultado esperado |
|---|---|
| Entrar con una persona que no está en Usuarios | Entra, pero no ve ningún informe (con asignación exigida en B6, Microsoft no la deja pasar: `AADSTS50105`) |
| Entrar con un permiso de lectura | Ve solo los informes de sus tablas |
| Consultas → una consulta sencilla | Tabla con resultados; en *Administración* no aparece ningún valor |
| Autor: pedir a Claude un informe | Aparece el borrador en **Revisión** |
| Revisor: vista previa y publicar | El informe aparece en **Informes** para quien tenga sus tablas |
| Un revisor intenta publicar su propio borrador | Lo impide: debe publicarlo otro revisor |
| Claude con el conector de consultas: «¿cuánto vendimos el mes pasado?» | Responde citando tabla, medidas y periodo |

## Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| `AADSTS50011` (redirect URI mismatch) | La URI del paso B1 no coincide con `SOFIBOT_PUBLIC_URL` + `/auth/callback` |
| `AADSTS50105` | Se exige asignación (paso B6) y la persona o su grupo no están asignados |
| `AADSTS65001` o `AADSTS90094` (se necesita aprobación) | Falta el consentimiento de administrador (paso B5) |
| `AADSTS7000215` / `invalid_client` en el log | Secreto incorrecto o caducado: nuevo secreto y cambiar `ENTRA_CLIENT_SECRET` |
| Consultas: «Tu sesión para consultas ha caducado» | Normal cada hora, o tras activar el servicio: **Volver a entrar** |
| Consultas: «no está activado» | Falta `SOFIBOT_QUERY_URL` en `.env` (paso D4) |
| Consultas: «No tienes tablas consultables» | Sus permisos de lectura no tienen tablas del catálogo (pasos D3, E1 y E2) |
| Entra pero no ve nada, o no tiene Administración | No está en Usuarios o su correo no es el de Microsoft (paso E2; el primer administrador, paso C3) |
| El conector de Claude dice `Audience doesn't match` | El ámbito del paso B3 no es `api://<id. de cliente>/access_as_user` |
| El conector de Claude dice `certificate verify failed` | Falta `SOFIBOT_CA_BUNDLE` (paso E4) |
| Las APIs responden 403 `does not have the Sofibot.… role` | Falta ese rol de funcionalidad en Administración → Usuarios (paso E2) |

Más casos: [09 · Entra ID](09-inicio-sesion-entra.md#problemas-frecuentes),
[11 · Consultas](11-consultas.md) y [Solución de problemas](solucion-de-problemas.md).

## Chuleta de comandos

| Comando | Qué hace |
|---|---|
| `docker compose ps` | Estado de los contenedores (`sofibot`, `consultas`, `proxy`) |
| `docker compose logs sofibot --tail 50` | Últimos mensajes del portal |
| `docker compose logs consultas --tail 50` | Últimos mensajes del servicio de consultas |
| `docker compose up -d` | Aplicar cambios de `.env` o `.env.consultas` |
| `docker compose run --rm sofibot sofibot catalog` | Comprobar el catálogo de consultas |
| `docker compose run --rm sofibot sofibot drafts` | Borradores de informes y su estado |
| `docker compose run --rm consultas sofibot consultas-registro consultas --out /app/consultas/consultas.csv` | Exportar el registro de consultas (sin valores) |
