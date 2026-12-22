# 10 · Funcionalidad 1: crear informes con IA por API

Un asistente de IA (Claude, Codex, Copilot…) puede escribir informes **sin acceso a la
carpeta del servidor** y **sin ver datos**: lee el esquema de las tablas Gold, escribe un
borrador del informe y lo envía a revisión. Una persona con el rol de revisor lo ve en una
vista previa y lo publica, o lo rechaza con un comentario.

```
 Autor + su asistente de IA                 Revisor (persona)                  Portal
 (rol Sofibot.Autor)                        (rol Sofibot.Revisor)
   lee el esquema de SUS tablas  ─┐
   escribe el borrador            ├─▶ /api/code ─▶ borrador ─▶ /revision: código,
   lo comprueba y lo envía       ─┘   (sin datos)    enviado     vista previa ─▶ publicar ─▶ informe
```

- La API **no devuelve datos** ni acepta SQL, y lo que escribe **no se ejecuta**.
- Cada persona entra con su cuenta de Microsoft: Sofibot sabe **quién** escribió, envió,
  previsualizó y publicó cada informe, y lo guarda en un registro.
- El autor solo ve el esquema de **sus** tablas (las de sus roles en `acceso/permisos.json`)
  y solo puede escribir informes sobre ellas. El revisor solo ve los borradores de sus tablas.

Es la funcionalidad 1 de Sofibot. La funcionalidad 2, consultar datos, es un camino
separado: ver [11 · Consultas de datos](11-consultas.md).

## Roles

Se dan a cada persona en **Administración → Usuarios** ([09 · Inicio de sesión con Entra ID](09-inicio-sesion-entra.md#permisos-de-funcionalidad)):

| Rol (valor) | Qué permite |
|---|---|
| `Sofibot.Autor` | Usar la API de informes: esquema y borradores de sus tablas |
| `Sofibot.Revisor` | Página `/revision` del portal: vista previa, publicar o rechazar |

Además, cada persona necesita uno o varios **permisos de lectura** (con sus tablas en `acceso/permisos.json`), como
para ver informes. Un revisor no puede publicar un borrador que haya enviado él mismo
(salvo con `SOFIBOT_REVIEW_OWN=1`).

## Activarla

En `.env`:

```ini
SOFIBOT_AUTH=entra          # o local: cada persona inicia sesión (necesario para la página de revisión)
```

Con `SOFIBOT_AUTH=entra` o `local`, la API de informes y el servidor MCP del portal están
**activados por defecto** para las personas con el rol `Sofibot.Autor`.
`SOFIBOT_CODE_API=off` los desactiva. `SOFIBOT_CODE_API=token` usa un token
compartido (`SOFIBOT_API_TOKEN`) **solo para pruebas**: no se sabe qué persona hizo cada
cosa, no se filtra por tablas y el registro pone "token compartido".

## Rutas

Todas con la cabecera `Authorization: Bearer <token de Entra ID del autor>`. El servidor
MCP (abajo) lo obtiene solo.

| Método y ruta | Qué hace |
|---|---|
| `GET /api/code/schema` | Esquema de las tablas del autor (columnas, tipos, descripciones) y `report_guide`, la guía para escribir informes, con el estilo de la plantilla del autor y su puesta a punto al final. Lee `reports/gold_schema.json`, no la base de datos |
| `GET /api/code/reports` | Informes publicados sobre sus tablas: nombre, descripción y tablas |
| `GET /api/code/drafts` | Borradores sobre sus tablas, con su estado |
| `POST /api/code/drafts` | Crear un borrador: `{"slug", "name", "table", "description"}` desde la plantilla, o `{"slug", "from_report": true}` como copia de un informe publicado |
| `GET /api/code/drafts/<slug>` | Estado, historial (quién hizo qué) y, si se rechazó, el comentario |
| `GET /api/code/drafts/<slug>/files/<fichero>` | Leer `report.json` o un `.py` |
| `PUT /api/code/drafts/<slug>/files/<fichero>` | Escribirlo: `{"content": "..."}` |
| `POST /api/code/drafts/<slug>/check` | Comprobación estática (abajo) |
| `POST /api/code/drafts/<slug>/submit` | Comprobar y enviar a revisión |
| `DELETE /api/code/drafts/<slug>` | Borrar el borrador (no afecta al informe publicado) |

Estados: `draft` (en edición) → `submitted` (enviado) → `published` (publicado) o
`rejected` (rechazado, con comentario). Cualquier cambio en un fichero lo devuelve a
`draft` y descarta su vista previa: lo que se publica es siempre lo que se revisó.

**La comprobación** (`check` y `submit`) revisa, sin ejecutar el código ni abrir la base de
datos, que `report.json` es válido, que los `.py` no tienen errores de sintaxis y que las
tablas Gold del código están en `tables`, en `gold_schema.json` y entre las del autor.
También revisa los `import` y los métodos de Sofibot: un informe solo puede usar la biblioteca
estándar de Python (sin red, procesos ni sistema), `sofibot_eqz`, pandas y numpy. Si importa
otra librería (matplotlib, openpyxl…) o llama a un método que esta versión de Sofibot no tiene
(`Chart.donut`), la comprobación dice el archivo y la línea, antes de llegar a la vista previa.
No puede saber si las consultas funcionan: eso se ve en la vista previa.

La guía que recibe la IA (`describe_schema`) incluye la sección «What this Sofibot has
installed», generada del propio servidor cada vez: la versión de Sofibot y de Python, las
librerías con su versión y los métodos de `Report`, `Chart`, `Workbook`, `Gold`… con sus
parámetros. Al actualizar Sofibot la IA lo sabe sola. Para dejar que los informes usen una
librería nueva, Datasofi la añade a `pyproject.toml` y a `REPORT_LIBRARIES` en
`src/sofibot_eqz/entorno.py`.

## Revisar y publicar: `/revision`

Las personas con el rol `Sofibot.Revisor` ven el enlace **Revisión** en el portal:

1. Lista de borradores sobre sus tablas, los enviados primero.
   También los escritos directamente en `reports/`, con la carpeta del proyecto como autor
   ([04 · Crear informes](04-crear-informes.md)).
2. En cada uno: el código, el historial y los botones:
   - **Generar vista previa**: ejecuta el borrador contra la base de datos, como un build,
     en una carpeta que solo ven los revisores. **Abrir vista previa** la muestra.
   - **Publicar**: copia el código a `reports/<informe>/` y, si hay vista previa, la pasa
     al portal en ese momento. Sin vista previa, se genera al publicarlo (o, si hay otro build en marcha,
     con **Generar ahora** en Informes).
   - **Rechazar**, con un comentario que el autor ve en su asistente.

Si el informe ya existía, su código anterior se guarda en
`reports/.borradores/.anteriores/<informe>-<fecha>/`.

Sin Entra ID, lo mismo en el servidor (queda registrado como "línea de comandos del servidor"):

```bash
docker compose run --rm sofibot sofibot drafts                    # borradores y su estado
docker compose run --rm sofibot sofibot publish <informe>         # publicar (después: sofibot build)
docker compose run --rm sofibot sofibot reject <informe> --comment "Usa meses completos"
```

Y por la API de administración (`SOFIBOT_ADMIN_TOKEN`, [05 · Operación](05-operacion.md)):
`GET /api/admin/drafts`, `GET /api/admin/drafts/<slug>/files/<fichero>`,
`POST /api/admin/drafts/<slug>/publish` y `POST /api/admin/drafts/<slug>/reject`.

## Registro: quién hizo qué

Cada operación queda en `reports/.borradores/registro.sqlite` (tabla `eventos`: fecha,
persona, operación, informe, detalle): crear, escribir, enviar, vista previa, publicar,
rechazar y borrar. El historial de un borrador se ve en `/revision/<informe>` y en
`GET /api/code/drafts/<slug>`. El log del portal también lo anota (`Report code API: ...`).

## Con qué cuenta actúa la IA

Con la que pulsó **Autorizar** al conectarla: los informes se envían a su nombre y solo usa sus tablas. La
IA lo sabe (herramienta `connected_account`: nombre, cuenta, tipo y permisos) y lo dice antes de enviar a
revisión; también se le puede preguntar *"¿con qué cuenta de Sofibot estás conectado?"*. Ese nombre y esa
cuenta (el correo, si es de Microsoft) llegan al proveedor de la IA. Para cambiar de cuenta, se entra en
Sofibot con la otra, en el navegador que abre la IA, y se vuelve a conectar.

## Conectar el asistente de IA: el portal es el servidor MCP (recomendado)

El portal sirve las herramientas MCP en **`<dirección del portal>/mcp`** (por ejemplo
`http://localhost:8080/mcp`). No hay nada que instalar en el equipo de cada persona ni tokens
que copiar. La página **Conectar tu IA** empieza con un **cuestionario**: unas preguntas tipo test (qué IA usa la
persona, dónde la usa, si su cuenta de Claude es de empresa o personal…) que, respuesta a respuesta, llegan a los pasos
de su caso. Debajo, plegada, está la lista completa de formas de conectar, para quien no quiera contestar:

| Quién | Qué hace |
|---|---|
| Quien crea informes con su IA | Abre su caso: Claude de la empresa, Claude personal, Claude con descarga, ChatGPT o la aplicación de Codex |
| Quien administra Claude en la empresa | Añade Sofibot a Claude una vez para todos (solo si el portal tiene dirección `https://`) |
| Desarrollador | Abre su IA en la carpeta del proyecto, donde la conexión ya está configurada, o usa la terminal |

En detalle:

1. Se añade la dirección a la IA:
   - **Claude Code**: `claude mcp add --transport http --scope user sofibot-informes http://localhost:8080/mcp`
     (con `--scope user` vale en cualquier carpeta) y `claude mcp login sofibot-informes`.
     En la carpeta del repositorio de Sofibot ya viene en `.mcp.json` y aprobado en
     `.claude/settings.json`: al abrir Claude Code allí por primera vez basta con confiar en la
     carpeta (Claude Code no acepta la aprobación de un repositorio en el que aún no se confía);
   - **Codex**: `codex mcp add sofibot-informes --url http://localhost:8080/mcp` y
     `codex mcp login sofibot-informes`;
     También sin terminal, en la aplicación de Codex: *Configuración → Servidores MCP*, añadir uno de
     tipo *Streamable HTTP* con esa dirección, reiniciar y pulsar *Authenticate*;
   - **ChatGPT**, solo si el portal se abre desde internet por HTTPS: en
     [sus complementos](https://chatgpt.com/plugins), *+ → Añadir servidor MCP personalizado*, con la
     dirección `https://<portal>/mcp` y autenticación *OAuth*, y *Crear como complemento*. OpenAI se
     conecta desde sus servidores. La cuenta tiene que poder crear complementos;
   - **Claude Desktop y claude.ai**, según desde dónde se abra el portal (la página **Conectar tu IA**
     lo explica así):
     - **solo desde la red de la empresa o con VPN, o si la organización no deja añadir conectores:
       extensión de Sofibot** (solo Claude Desktop). En **Conectar tu IA**, *Descargar la extensión* (`sofibot-informes.mcpb`), doble clic e *Instalar*. Si Windows pregunta con qué
       abrirlo, se arrastra a la ventana de Claude Desktop o se instala en *Configuración →
       Extensiones → Configuración avanzada → Instalar extensión…*. Es `sofibot-mcp.exe` en
       modo `portal` (`mcp-server/sofibot_portal_mcp.py`): corre en el equipo de la persona, así que
       llega al portal aunque solo se abra desde la red de la empresa, y pasa las peticiones de Claude
       a `/mcp`. Guarda su acceso en `%USERPROFILE%\.sofibot\` (nunca contraseñas ni datos) y lo
       renueva solo. El portal genera el fichero con su propia dirección; necesita
       `mcp-server/dist/sofibot-mcp.exe` en la imagen (`mcp-server/build-exe.ps1`);
     - **desde internet, por HTTPS: Conectores de Claude**, sin descargar nada. Se añade una vez, con la
       dirección `https://<portal>/mcp`: en un plan Team o Enterprise, el propietario de la organización en
       [Configuración de la organización → Conectores](https://claude.ai/admin-settings/connectors)
       (*Añadir → Personalizado → Web*); con un Claude personal, cada uno en
       [sus conectores](https://claude.ai/customize/connectors). Después, cada persona solo lo busca en
       [sus conectores](https://claude.ai/customize/connectors/yours), pulsa *Conectar* y autoriza con su
       cuenta. No hay que activar *Auto-connect*: cada uno entra con la suya.
       Anthropic se conecta desde sus servidores, por eso el portal tiene que estar en internet.

   El portal no puede saber si está en internet: lo deduce de la dirección (`https://` y no `localhost`
   cuenta como internet). Si Sofibot solo se abre desde la red de la empresa aunque tenga dirección `https://`,
   un administrador lo indica en **Administración → Conectar la IA** (o `SOFIBOT_RED=interna`): entonces la
   página ofrece la extensión de Claude Desktop y Codex, y explica que ChatGPT y claude.ai no pueden llegar.

   El conector anterior (`sofibot-mcp.exe informes|consultas`, abajo) sigue funcionando a la vez: quien ya lo
   tiene no cambia nada, y es el que permite consultar datos.
2. La primera vez, la IA abre el navegador en Sofibot (en Claude Code, con `claude mcp login sofibot-informes` o `/mcp`). La persona
   entra con su cuenta local o de Microsoft, ve qué pide la IA y pulsa **Autorizar**.
3. Desde entonces la IA trabaja con los roles y las tablas de esa persona. La página **Conectar tu
   IA** del portal muestra la dirección y los comandos exactos.

Cómo funciona (especificación de autorización de MCP, OAuth 2.1):

- `/mcp` sin token responde 401 e indica dónde iniciar sesión
  (`/.well-known/oauth-protected-resource/mcp`, `/.well-known/oauth-authorization-server`). Las
  direcciones se construyen con la que usó la IA, así que funciona con cualquier nombre o puerto,
  también detrás del proxy HTTPS.
- La IA se registra sola (`/oauth/register`), pero **solo con direcciones de vuelta en el mismo
  equipo** (`http://localhost`, `127.0.0.1`) **o las direcciones oficiales de Claude y ChatGPT**
  (`https://claude.ai/api/mcp/auth_callback`, `https://chatgpt.com/connector/oauth/<id>` y
  `https://chatgpt.com/connector_platform_oauth_redirect`): un enlace no puede mandar la autorización de una
  persona a otro servidor. Con ellas siempre hay que pulsar **Autorizar**, también con
  `SOFIBOT_MCP_AUTO_AUTHORIZE=1`. Para añadir otra, `SOFIBOT_MCP_REDIRECT_URIS` (separadas por comas).
  Los clientes registrados se guardan en `ajustes/clientes-mcp.json`; los rechazados quedan en el log.
- `/oauth/authorize` exige PKCE (S256) y lleva a `/oauth/autorizar`, una página del portal con
  el inicio de sesión normal, donde la persona autoriza o cancela. Con
  `SOFIBOT_MCP_AUTO_AUTHORIZE=1`, si la persona ya ha iniciado sesión en Sofibot, la página se
  aprueba sola (queda en el log). Está desactivado por defecto: la página enseña qué IA pide actuar
  en nombre de la persona, y sin ella un programa de su propio equipo podría conseguir ese acceso
  sin que lo viera.
- Los tokens los firma Sofibot (la misma clave que los de las cuentas locales): el de acceso dura
  1 hora y el de renovación `SOFIBOT_LOCAL_TOKEN_DAYS` días (30), y cada renovación lo cambia.
  En cada uso se comprueba que la persona sigue pudiendo: si una cuenta local cambia de
  contraseña (o `sofibot local-account revoke`), o alguien pierde el rol `Sofibot.Autor`, deja de
  funcionar al momento.
- Claude Desktop y claude.ai se conectan desde los servidores de Anthropic: solo llegan al
  portal si tiene una dirección HTTPS pública. Para ellos sigue el conector instalado en el
  equipo (abajo).

## Conectar el asistente de IA con el conector instalado en el equipo

`mcp-server/sofibot_informes_mcp.py` presenta la API como herramientas MCP (`describe_schema`,
`list_reports`, `list_drafts`, `create_draft`, `read_file`, `write_file`, `check_draft`,
`submit_draft`, `draft_status`, `delete_draft`) para Claude Code, Claude Desktop, Codex u
otros clientes. `draft_status` incluye `reviewer_view`: la configuración que el revisor guardó
en la barra de Revisión, sin los valores de los filtros. Se instala en el equipo del autor, no en el servidor. La forma más sencilla
es la página **Conectar tu IA** del portal: descarga `sofibot-conectar.zip` con
`sofibot-mcp.exe` (los dos conectores en un programa de Windows, sin Python). Con doble clic,
el programa inicia sesión, comprueba los roles y configura Claude Desktop, Claude Code y
Codex él solo; la página también da la configuración manual. Datasofi genera el `.exe` con
`mcp-server/build-exe.ps1` antes de construir la imagen. Con Python, a mano:

```bash
python -m venv .venv-mcp
.venv-mcp/bin/pip install -r mcp-server/requirements.txt        # Windows: .venv-mcp\Scripts\pip
```

Configuración para Claude Code (`.mcp.json` en la carpeta donde se trabaja; en Windows,
`"command": ".venv-mcp/Scripts/python.exe"`):

```json
{
  "mcpServers": {
    "sofibot": {
      "type": "stdio",
      "command": ".venv-mcp/bin/python",
      "args": ["mcp-server/sofibot_informes_mcp.py"],
      "env": {
        "SOFIBOT_URL": "https://informes.empresa.local",
        "SOFIBOT_ENTRA_TENANT_ID": "<Id. de directorio (inquilino)>",
        "SOFIBOT_ENTRA_CLIENT_ID": "<Id. de aplicación (cliente) de Sofibot>"
      }
    }
  }
}
```

La primera vez que el asistente usa una herramienta se abre el navegador para iniciar
sesión con Microsoft. La sesión se guarda en `~/.sofibot/msal-cache.json` (solo en ese
equipo) y las siguientes llamadas no piden nada. Si el portal usa un certificado de una
CA interna: `"SOFIBOT_CA_BUNDLE": "<ruta al certificado de la CA>"`.

Después basta con pedir el informe: *"crea un informe de ventas por tienda de los últimos
12 meses, con Excel"*. El asistente sigue la guía que devuelve `describe_schema` y envía
el borrador cuando se lo pidáis.

## Con una cuenta local (sin Microsoft)

Una cuenta local ([09 · Cuentas locales](09-inicio-sesion-entra.md#cuentas-locales-sin-entra-id))
no puede iniciar sesión con Microsoft: su conector usa un **token personal** que genera en
**Conectar tu IA → Generar token personal** (variable `SOFIBOT_API_TOKEN` del conector), firmado
por Sofibot con `SOFIBOT_LOCAL_SECRET`. Tiene los mismos roles y tablas que la cuenta, caduca y
deja de valer al cambiar su contraseña.

## Seguridad

- La IA trabaja **solo con la estructura** de las tablas del autor: ninguna ruta devuelve
  filas, totales, recuentos ni resultados ([06 · Seguridad](06-seguridad.md)).
- El código no se ejecuta hasta que un revisor genera la vista previa. La vista previa
  tiene datos reales y solo la ven revisores con permiso sobre esas tablas; nunca vuelve a
  la IA.
- La API no tiene credenciales de SQL Server: solo el build y la vista previa usan el login
  de solo lectura.
