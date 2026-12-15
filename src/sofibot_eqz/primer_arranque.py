"""First start: create the first administrator from the browser, without a terminal or .env.

While nobody can open Administración (no local account with Sofibot.Admin, and no Entra ID
administrator who has signed in), the sign-in page sends people to /auth/inicio. There, whoever
installed Sofibot types a one-time code that only the server's log shows
(docker compose logs sofibot) and chooses how the administrator will sign in:

- contrasena: a local account with user name and password (cuentas-locales.json);
- totp: a local account with password and the code of an authenticator app (cuentas-totp.json):
  the QR code is shown right away and the account is created once a code from the app is right;
- entra: their Microsoft account. The Entra ID settings are checked with Microsoft and saved
  (ajustes/portal.json, as in Administración → Microsoft Entra ID) and their e-mail is given every
  function role in usuarios.json. Setup stays open (marker acceso/.inicio-entra, and the code
  stays valid) until that person actually signs in with Microsoft: a wrong redirect URI cannot
  lock the installation.

The code is kept in acceso/.codigo-inicial (readable by the portal's user only) and deleted once
used: reaching the portal is not enough to take it over, reading the server's log is needed.
Local accounts created here have full access (every function role and every Gold table), like
the emergency administrator of docs/09-inicio-sesion-entra.md.
"""
from html import escape
import logging
import os
import secrets
import threading
import time
from urllib.parse import parse_qs, quote, urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

from . import access, auth, config, identity, portal_settings, ui

log = logging.getLogger("sofibot")
router = APIRouter(prefix="/auth/inicio")
CODE_FILE = ".codigo-inicial"
ENTRA_MARKER = ".inicio-entra"
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I/L: read from a log and typed by hand
WAYS = ("contrasena", "totp", "entra")
MOBILE_MINUTES = 15
# TOTP setup between its two pages: key -> (user, full name, password hash, secret, time). In
# memory, never in the (signed, not encrypted) session cookie.
_mobile: dict[str, tuple[str, str, str, str, float]] = {}
_mobile_lock = threading.Lock()


def code_file():
    return config.ACCESS_DIR / CODE_FILE


def entra_marker():
    return config.ACCESS_DIR / ENTRA_MARKER


def entra_pending() -> str:
    """The e-mail of the Entra ID administrator chosen here who has not signed in yet, or ""."""
    try:
        return entra_marker().read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def needs_setup() -> bool:
    """Per-person sign-in and nobody who can open Administración."""
    if not auth.per_user():
        return False
    try:
        for kind in access.enabled_kinds():
            if any(identity.ROLE_ADMIN in a["roles"] for a in access.read_accounts(kind).values()):
                return False
    except access.PermissionsError:
        return False  # a broken accounts file is fixed by hand, not replaced by a new administrator
    if entra_pending():
        return True  # chosen here, not signed in with Microsoft yet
    if auth.entra_ready():
        try:
            if any(identity.ROLE_ADMIN in roles for roles in access.read_users().values()):
                return False
        except access.PermissionsError:
            return False
    return True


def code(announce: bool = True) -> str:
    """The one-time code, created (and written to the log) if there is none yet."""
    path = code_file()
    try:
        value = path.read_text(encoding="utf-8").strip()
        if value:
            return value
    except FileNotFoundError:
        pass
    value = "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3))
    _write_private(path, value)
    if announce:
        announce_code(value)
    return value


def _write_private(path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(value + "\n", encoding="utf-8")
    try:
        temporary.chmod(0o600)
    except OSError:
        pass
    os.replace(temporary, path)


def announce_code(value: str) -> None:
    line = "=" * 72
    log.warning("\n%s\n  CONFIGURACIÓN INICIAL DE SOFIBOT\n  Abre el portal en el navegador (página /auth/inicio) y crea el administrador.\n"
                "  Código de configuración inicial:  %s\n  (se puede usar una sola vez)\n%s", line, value, line)


def startup() -> None:
    """At start-up: while setup is needed, (re)print the code so that it is in the latest log."""
    if needs_setup():
        try:
            announce_code(code(announce=False))
        except OSError as exc:
            log.warning("Cannot write the first-start code in acceso/ (%s): create the administrator with  "
                        "sofibot local-account add", exc)


def _finish() -> None:
    """Setup done: the code and the pending Entra ID choice go."""
    for path in (code_file(), entra_marker()):
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def entra_signed_in(email: str) -> None:
    """Called after every Microsoft sign-in: the administrator chosen here has made it."""
    pending = entra_pending()
    if pending and (email or "").strip().casefold() == pending:
        _finish()
        log.info("First-start setup: Entra ID administrator %s signed in", pending)


ERRORS = {"1": "El código no es correcto. Cópialo del registro del servidor (ver «¿Dónde está el código?»).",
          "2": "Demasiados intentos fallidos. Espera unos minutos y vuelve a intentarlo.",
          "3": "El formulario ha caducado: vuelve a intentarlo.",
          "4": "Usuario: de 2 a 64 letras minúsculas, números, puntos, guiones o guiones bajos, sin espacios ni «@».",
          "5": f"La contraseña necesita {identity.MIN_PASSWORD} caracteres o más.",
          "6": "Las dos contraseñas no coinciden.",
          "7": "Esta instalación no admite cuentas solo con contraseña (SOFIBOT_LOCAL_ACCOUNTS): elige otra opción.",
          "8": "Esta instalación no admite cuentas con código del móvil (SOFIBOT_LOCAL_ACCOUNTS): elige otra opción.",
          "9": "Código del móvil incorrecto. Escribe el que muestra ahora la aplicación.",
          "10": "Correo: escribe tu dirección de Microsoft de la empresa (nombre@empresa.com).",
          "11": "Ya hay una cuenta local con ese usuario, del otro tipo: elige otro nombre."}
WRONG = {"1": "codigo", "4": "usuario", "5": "contrasena", "6": "repetir", "9": "codigo", "10": "correo", "11": "usuario"}

# Where the code is: two places side by side, the same in the welcome page and in the forms.
CODE_PLACES = ("""<div class="places"><div><b>Docker Desktop</b><span>Containers → sofibot → Logs</span></div>
<div><b>Terminal</b><span>En la carpeta de Sofibot:</span><span class="command"><code>docker compose logs sofibot</code>
<button type="button" class="copy" data-copy="docker compose logs sofibot" title="Copiar el comando" aria-label="Copiar el comando">"""
                + ui.svg("copy", 18) + ui.svg("check", 18) + """</button></span></div></div>""")

CHOOSE = """<div class="login welcome">{pending}
<p class="lead">Crea la <b>primera cuenta de administrador</b>.<br>Con ella configurarás el resto desde el navegador, paso a paso.</p>
<h2>¿Cómo vas a entrar en Sofibot?</h2>
<div class="choices">
<a class="choice" data-viz="contrasena" href="/auth/inicio?via=contrasena"><i class="icon">""" + ui.svg("user") + """</i><em>Lo más rápido</em>
<b>Usuario y contraseña</b><span>Para probar Sofibot o si solo se abre en este equipo.</span></a>
<a class="choice" data-viz="totp" href="/auth/inicio?via=totp"><i class="icon">""" + ui.svg("mobile") + """</i><em>Más seguro</em>
<b>Contraseña y código del móvil</b><span>Añade un código de 6 dígitos de Microsoft Authenticator u otra aplicación.</span></a>
<a class="choice" data-viz="entra" href="/auth/inicio?via=entra"><i class="icon">""" + ui.svg("microsoft") + """</i><em>Para empresas</em>
<b>Cuenta de Microsoft</b><span>Con Entra ID, si usáis Microsoft 365. Registrar Sofibot lleva unos 5 minutos.</span></a>
</div>
<p class="note center">Más adelante podrás añadir las otras formas de entrar, para ti y para los demás.</p></div>"""

HEAD = """<form method="post" action="/auth/inicio" class="login" data-viz="{via}">
<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="via" value="{via}">
<a class="back" href="/auth/inicio">← Elegir otra forma de entrar</a>
<h2><span class="num">1</span>Código de configuración inicial</h2>
<label>Código<input name="codigo" placeholder="ABCD-EFGH-JKMN" autocomplete="off" autocapitalize="characters" required autofocus></label>
<details{open}><summary>¿Dónde está el código?</summary><p class="note">En el registro del servidor, para que solo pueda
usarlo quien ha instalado Sofibot:</p>""" + CODE_PLACES + """</details>"""

LOCAL = """<h2><span class="num">2</span>Tu cuenta de administrador</h2>
<div class="pair"><label>Usuario<input name="usuario" value="{user}" autocomplete="username" pattern="[a-z0-9][a-z0-9._\\-]{{1,63}}" required></label>
<label>Tu nombre (opcional)<input name="nombre" value="{name}" autocomplete="name"></label></div>
<div class="pair"><label>Contraseña (mínimo {minimum})<input name="contrasena" type="password" autocomplete="new-password" minlength="{minimum}" required></label>
<label>Repítela<input name="repetir" type="password" autocomplete="new-password" minlength="{minimum}" required></label></div>
<p class="note">Es una cuenta local con acceso total: guarda la contraseña en tu gestor de contraseñas.</p>
{error}<button>{button}</button></form>"""

ENTRA = """<h2><span class="num">2</span>Registrar Sofibot en Microsoft</h2>
<details open><summary>Cómo hacerlo, en 4 pasos</summary><ol class="note">
<li>Abre <a class="link" href="https://entra.microsoft.com" target="_blank" rel="noopener">entra.microsoft.com</a>
con una cuenta que pueda registrar aplicaciones: <b>Aplicaciones → Registros de aplicaciones → Nuevo registro</b>.</li>
<li>Nombre <code>Sofibot</code>, <b>solo las cuentas de este directorio organizativo</b>, y como URI de redirección
(plataforma <b>Web</b>): <code>{redirect}</code></li>
<li>En <b>Información general</b> copia el Id. de directorio (inquilino) y el Id. de aplicación (cliente).</li>
<li>En <b>Certificados y secretos → Nuevo secreto de cliente</b> copia su <b>Valor</b> (no el «Id. de secreto»).</li>
</ol></details>
<h2><span class="num">3</span>Datos del registro</h2>{plain_http}
<label>Id. de directorio (inquilino)<input name="ENTRA_TENANT_ID" value="{tenant}" autocomplete="off" required
 placeholder="00000000-0000-0000-0000-000000000000"></label>
<label>Id. de aplicación (cliente)<input name="ENTRA_CLIENT_ID" value="{client}" autocomplete="off" required
 placeholder="00000000-0000-0000-0000-000000000000"></label>
<label>Secreto de cliente<input name="ENTRA_CLIENT_SECRET" type="password" autocomplete="new-password" required></label>
<label>Dirección del portal<input name="SOFIBOT_PUBLIC_URL" value="{public}" autocomplete="off" required></label>
<p class="note">La que se escribe en el navegador para abrir Sofibot; la URI de redirección es esta dirección +
<code>/auth/callback</code>.</p>
<h2><span class="num">4</span>Tu cuenta</h2>
<label>Tu correo de Microsoft<input name="correo" type="email" value="{email}" autocomplete="email" required></label>
<p class="note">Esta persona será administradora de Sofibot. Al pulsar el botón, Sofibot comprueba los datos con
Microsoft (unos segundos) y te lleva a iniciar sesión.</p>
{error}<button>Comprobar y entrar con Microsoft</button></form>"""

MOBILE = """<form method="post" action="/auth/inicio/movil" class="login" data-viz="totp">
<input type="hidden" name="csrf" value="{csrf}">
<p>Último paso para <b>{user}</b>: el código del móvil.</p>
<h2><span class="num">3</span>Escanea el código QR</h2><p class="note">Con una aplicación de autenticación. En Microsoft
Authenticator: <i>Agregar cuenta → Otra cuenta</i>. Solo tú lo ves.</p><div class="center"><div class="qr">{qr}</div></div>
<details><summary>No puedo escanearlo</summary><p class="note">Elige <i>Escribir código manualmente</i>: cuenta <b>{user}</b>, clave secreta
<code>{key}</code> (basada en tiempo, 6 dígitos).</p></details>
<h2><span class="num">4</span>Comprueba</h2>
<label>Código de 6 dígitos que muestra ahora la aplicación<input name="codigo" inputmode="numeric"
autocomplete="one-time-code" pattern="[0-9 ]{{6,7}}" maxlength="7" required autofocus></label>
{error}<button>Crear el administrador y entrar</button> <a class="other" href="/auth/inicio">Volver a empezar</a></form>"""


def _csrf(request: Request) -> str:
    token = request.session.get("login_csrf") or secrets.token_urlsafe(24)
    request.session["login_csrf"] = token
    return token


def _respond(request: Request, body: str, status: int = 200) -> HTMLResponse:
    warning = auth.PLAIN_HTTP if auth.plain_http_from_network(request) else ""
    response = HTMLResponse(auth.PAGE.format(title="Bienvenido a Sofibot", message="", action=warning + body)
                            .replace("<p></p>", ""), status)
    response.headers["Cache-Control"] = "no-store"
    return response


def form(request: Request, via: str, message: str = "", values: dict | None = None, status: int = 200,
         wrong=()) -> HTMLResponse:
    values = values or {}
    head = HEAD.format(csrf=escape(_csrf(request)), via=via,
                       open=" open" if message == ERRORS["1"] else "")
    if via == "entra":
        public = (values.get("SOFIBOT_PUBLIC_URL") or os.environ.get("SOFIBOT_PUBLIC_URL", "").strip()
                  or str(request.base_url).rstrip("/"))
        plain_http = "" if public.startswith(("https://", "http://localhost")) else (
            '<p class="error">Microsoft solo acepta direcciones https:// (o http://localhost en este mismo equipo). '
            'Para entrar desde otros equipos, el portal necesita HTTPS (docs/08-acceso-https.md).</p>')
        body = ENTRA.format(error=auth.error_html(message, *wrong), redirect=escape(public.rstrip("/") + "/auth/callback"), plain_http=plain_http,
                            tenant=escape(values.get("ENTRA_TENANT_ID", "")), client=escape(values.get("ENTRA_CLIENT_ID", "")),
                            public=escape(public), email=escape(values.get("correo", "")))
    else:
        body = LOCAL.format(error=auth.error_html(message, *wrong), user=escape(values.get("usuario", "admin")[:64]), name=escape(values.get("nombre", "")[:100]),
                            minimum=identity.MIN_PASSWORD,
                            button="Seguir: el código del móvil" if via == "totp" else "Crear el administrador y entrar")
    return _respond(request, head + body, status)


@router.get("")
def setup_form(request: Request, via: str = "", error: str = "", usuario: str = "admin", nombre: str = ""):
    if not needs_setup():
        return RedirectResponse("/auth/login", 302)
    try:
        code()
    except OSError as exc:
        log.warning("Cannot write the first-start code in acceso/: %s", exc)
        return auth.page("No se puede preparar la configuración inicial",
                         "El portal no puede escribir en la carpeta acceso/ del servidor. Comprueba que existe y que "
                         "el portal puede escribir en ella (en Linux: sudo chown -R 10001:10001 acceso).", status=500)
    if via in WAYS:
        return form(request, via, ERRORS.get(error, ""), {"usuario": usuario, "nombre": nombre},
                    400 if error else 200, [WRONG[error]] if error in WRONG else [])
    pending = entra_pending()
    notice = (f'<p class="note"><b>Microsoft Entra ID ya está configurado</b> para <b>{escape(pending)}</b>, que todavía '
              f'no ha entrado.</p><a href="/auth/microsoft?next=/admin">Iniciar sesión con Microsoft</a>'
              f'<p class="note">Si Microsoft da un error, vuelve a elegir «Mi cuenta de Microsoft» y corrige los datos, '
              f'o elige otra opción.</p>' if pending and auth.entra_ready() else "")
    return _respond(request, CHOOSE.format(pending=notice))


@router.post("")
async def create_administrator(request: Request):
    if not needs_setup():
        return RedirectResponse("/auth/login", 303)
    fields = parse_qs((await request.body()).decode("utf-8", "replace"), keep_blank_values=True)
    field = lambda name: (fields.get(name) or [""])[0]  # noqa: E731
    via = field("via") if field("via") in WAYS else "contrasena"
    name = field("usuario").strip().casefold()[:64]
    full_name = " ".join(field("nombre").split())[:100]
    back = lambda error: RedirectResponse("/auth/inicio?" + urlencode(  # noqa: E731
        {"via": via, "error": error, "usuario": name if access.USERNAME.fullmatch(name) else "", "nombre": full_name}), 303)
    expected = request.session.get("login_csrf", "")
    if not expected or not secrets.compare_digest(field("csrf").encode(), expected.encode()):
        return back("3")
    address = request.client.host if request.client else "?"
    keys, now = ["inicio", f"ip:{address}"], time.monotonic()
    if auth._blocked(keys, now):
        log.warning("First-start setup blocked after repeated failures from %s", address)
        return back("2")
    typed = field("codigo").strip().upper().replace(" ", "")
    try:
        expected_code = code(announce=False)
    except OSError:
        return back("3")
    if not secrets.compare_digest(typed.encode(), expected_code.encode()):
        auth._failed(keys, now)
        log.warning("First-start setup: wrong code from %s", address)
        return back("1")
    if via == "entra":
        return await _entra(request, fields, address)
    if not access.USERNAME.fullmatch(name):
        return back("4")
    password = field("contrasena")
    if len(password) < identity.MIN_PASSWORD:
        return back("5")
    if field("repetir") != password:
        return back("6")
    kind = access.TOTP if via == "totp" else access.PASSWORD
    if kind not in access.enabled_kinds():
        return back("8" if via == "totp" else "7")
    other = access.PASSWORD if kind == access.TOTP else access.TOTP
    try:
        taken = name in access.read_accounts(other)
    except access.PermissionsError:
        taken = True
    if taken:  # a name in both files signs in with neither
        return back("11")
    hashed = await run_in_threadpool(identity.hash_password, password)
    if via == "totp":
        key = secrets.token_urlsafe(24)
        with _mobile_lock:
            for old in [k for k, v in _mobile.items() if time.time() - v[4] > MOBILE_MINUTES * 60]:
                del _mobile[old]
            _mobile[key] = (name, full_name or name, hashed, identity.new_totp_secret(), time.time())
        request.session["inicio_movil"] = key
        return RedirectResponse("/auth/inicio/movil", 303)
    _create(access.PASSWORD, name, full_name or name, hashed, None)
    log.info("First-start setup: administrator %s created from %s", name, address)
    return auth.signed_in(request, access.read_local_accounts()[name], name, address, "/admin")


def _create(kind: str, name: str, full_name: str, hashed: str, secret: str | None) -> None:
    accounts = {n: dict(a) for n, a in access.read_accounts(kind).items()}
    version = accounts.get(name, {}).get("version", 0) + 1
    accounts[name] = {"nombre": full_name, "hash": hashed, "version": version,
                      "roles": [*identity.FUNCTION_ROLES, access.ALL], "totp": secret}
    access.save_accounts(kind, accounts)
    _finish()


async def _entra(request: Request, fields: dict, address: str):
    from .admin import entra_check, entra_form_values, wrong_fields

    shown = {k: (fields.get(k) or [""])[0].strip() for k in (*portal_settings.ENTRA_KEYS, "correo")}
    shown.pop("ENTRA_CLIENT_SECRET")
    values, problems = entra_form_values(fields)
    email = shown["correo"].casefold()
    if not access.EMAIL.fullmatch(email):
        problems.append(ERRORS["10"])
    if problems:
        return form(request, "entra", " ".join(problems), shown, 400, wrong_fields(problems))
    ok, problem = await run_in_threadpool(entra_check, values)
    if not ok:
        return form(request, "entra", f"Microsoft no acepta estos datos. {problem} Vuelve a escribir el secreto.",
                    shown, 400)
    try:
        portal_settings.save({**portal_settings.saved(), **values, "SOFIBOT_AUTH": "entra"})
        users = {e: list(r) for e, r in access.load_users().items()}
        users[email] = sorted({*users.get(email, ()), *identity.FUNCTION_ROLES})
        access.save_users(users)
        _write_private(entra_marker(), email)
    except (OSError, access.PermissionsError) as exc:
        log.warning("First-start setup: cannot save the Entra ID settings: %s", exc)
        return form(request, "entra", "No se puede guardar en las carpetas ajustes/ o acceso/ del servidor: comprueba "
                    "que existen y que el portal puede escribir en ellas.", shown, 500)
    log.info("First-start setup: Entra ID configured from %s, administrator %s (until they sign in, setup stays open)",
             address, email)
    return RedirectResponse("/auth/microsoft?next=" + quote("/admin"), 303)


def pending_mobile(request: Request) -> tuple[str, str, str, str] | None:
    key = request.session.get("inicio_movil") or ""
    with _mobile_lock:
        found = _mobile.get(key)
    if found is None or time.time() - found[4] > MOBILE_MINUTES * 60:
        return None
    return found[:4]


@router.get("/movil")
def mobile_form(request: Request, error: str = ""):
    found = pending_mobile(request) if needs_setup() else None
    if found is None:
        return RedirectResponse("/auth/inicio", 302)
    name, _, _, secret = found
    key = " ".join(secret[i:i + 4] for i in range(0, len(secret), 4))
    body = MOBILE.format(error=auth.error_html(ERRORS.get(error, ""), *([WRONG[error]] if error in WRONG else [])), csrf=escape(_csrf(request)), user=escape(name),
                         qr=auth.qr_svg(identity.totp_uri(name, secret)), key=key)
    return _respond(request, body, 400 if error else 200)


@router.post("/movil")
async def mobile_check(request: Request):
    found = pending_mobile(request) if needs_setup() else None
    if found is None:
        return RedirectResponse("/auth/inicio", 303)
    fields = parse_qs((await request.body()).decode("utf-8", "replace"), keep_blank_values=True)
    field = lambda name: (fields.get(name) or [""])[0]  # noqa: E731
    expected = request.session.get("login_csrf", "")
    if not expected or not secrets.compare_digest(field("csrf").encode(), expected.encode()):
        return RedirectResponse("/auth/inicio/movil?error=3", 303)
    address = request.client.host if request.client else "?"
    keys, now = ["inicio", f"ip:{address}"], time.monotonic()
    if auth._blocked(keys, now):
        return RedirectResponse("/auth/inicio/movil?error=2", 303)
    name, full_name, hashed, secret = found
    step = identity.totp_step(secret, field("codigo").replace(" ", ""))
    if step is None:
        auth._failed(keys, now)
        return RedirectResponse("/auth/inicio/movil?error=9", 303)
    _create(access.TOTP, name, full_name, hashed, secret)
    with _mobile_lock:
        _mobile.pop(request.session.get("inicio_movil"), None)
    with auth._used_steps_lock:  # the code just typed cannot also sign in again
        auth._used_steps[name] = max(step, auth._used_steps.get(name, -1))
    log.info("First-start setup: administrator %s (with TOTP) created from %s", name, address)
    return auth.signed_in(request, access.read_totp_accounts()[name], name, address, "/admin")
