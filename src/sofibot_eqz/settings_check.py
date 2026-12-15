"""sofibot config: which settings are filled in and which are missing, never their values.

Its output can be pasted to anyone, including an AI assistant guiding the installation
(INSTALAR-CON-IA.md): it shows only variable names, "filled in" or "missing", and the few
settings that are modes (sql/entra, on/off, the Gold schema name), never a host, a user, a
password, a token or a URL.
"""
import os

from . import auth, config, drafts, identity
from .db import AUTH_MODES, sql_environment

FILLED, MISSING, SHORT = "rellena", "FALTA", "DEMASIADO CORTA"
# Settings that are a mode, not an address or a secret: their value may be shown.
SHOWN = ("SQLSERVER_AUTH", "SQLSERVER_GOLD_SCHEMA", "SQLSERVER_ENCRYPT", "SQLSERVER_TRUST_CERTIFICATE",
         "SOFIBOT_BIND", "SOFIBOT_QUERY_ENABLED")


def _status(env, name: str, minimum: int = 1) -> str:
    value = env.get(name, "").strip()
    if not value:
        return MISSING
    return SHORT if len(value) < minimum else FILLED


def _sql(env, lines: list, problems: list) -> None:
    sql_auth = env.get("SQLSERVER_AUTH", "sql").strip() or "sql"
    if sql_auth not in AUTH_MODES:
        problems.append(f"SQLSERVER_AUTH debe ser {' | '.join(AUTH_MODES)}")
    lines.append("SQL Server")
    names = ["SQLSERVER_HOST", "SQLSERVER_DATABASE"]
    if sql_auth != "windows":
        names += ["SQLSERVER_USER", "SQLSERVER_PASSWORD"]
    for name in names:
        status = _status(env, name)
        lines.append(f"  {name:32} {status}")
        if status == MISSING:
            problems.append(f"{name} está vacía")
    for name in SHOWN[:4]:
        default = {"SQLSERVER_AUTH": "sql", "SQLSERVER_GOLD_SCHEMA": "gold", "SQLSERVER_ENCRYPT": "yes",
                   "SQLSERVER_TRUST_CERTIFICATE": "0"}[name]
        lines.append(f"  {name:32} {env.get(name, '').strip() or default}")
    if env.get("SQLSERVER_TRUST_CERTIFICATE", "").strip() == "1":
        lines.append("  Aviso: SQLSERVER_TRUST_CERTIFICATE=1 solo es para un SQL Server de prueba")


def _local_secret(env, lines: list, problems: list) -> bool:
    """SOFIBOT_LOCAL_SECRET: optional; the same value in the portal and the query service."""
    value = env.get("SOFIBOT_LOCAL_SECRET", "").strip()
    if not value:
        generated = identity.token_secret({}) is not None
        lines.append(f"  {'SOFIBOT_LOCAL_SECRET':32} vacía: "
                     + ("se usa la generada en acceso/" if generated else "el portal la genera al arrancar en acceso/"))
        return generated
    usable = identity.local_secret(env) is not None
    lines.append(f"  {'SOFIBOT_LOCAL_SECRET':32} {FILLED if usable else SHORT + ' o igual a otro token'}")
    if not usable:
        problems.append("SOFIBOT_LOCAL_SECRET necesita 32 caracteres o más y ser distinta de los otros tokens")
    return usable


def sql_missing(env=None) -> list[str]:
    """The SQL Server settings still empty (or SQLSERVER_AUTH if it is not valid), in .env or saved from the portal."""
    env = sql_environment() if env is None else env
    sql_auth = env.get("SQLSERVER_AUTH", "").strip() or "sql"
    if sql_auth not in AUTH_MODES:
        return ["SQLSERVER_AUTH"]
    names = ["SQLSERVER_HOST", "SQLSERVER_DATABASE"] + (["SQLSERVER_USER", "SQLSERVER_PASSWORD"] if sql_auth != "windows" else [])
    return [name for name in names if not env.get(name, "").strip()]


def pending(env=None, schema_exists: bool | None = None) -> list[dict]:
    """What is still to configure, for the administration page: each item says which settings are
    missing, what does not work until then and how to fix it. Names only, never values.

    The portal starts without them: a person signs in with a local account and sees this list."""
    env = sql_environment() if env is None else env
    if schema_exists is None:
        schema_exists = (config.REPORTS_DIR / config.SCHEMA_FILE.name).is_file()
    items = []
    missing = sql_missing(env)
    if missing:
        items.append({
            "area": "Conexión con SQL Server", "settings": missing, "required": True,
            "effect": "El portal, el inicio de sesión y la administración funcionan, pero no se pueden generar "
                      "informes, comprobar la conexión ni crear el contrato de esquema.",
            "how": "En Administración → Conexión a SQL Server, o en .env (en producción Linux, la contraseña en "
                   "/etc/sofibot/secretos.env) y docker compose up -d. El login debe ser de solo lectura: "
                   "sql/crear-login-lectura.sql."})
    elif not schema_exists:
        items.append({
            "area": "Contrato de esquema", "settings": ["reports/gold_schema.json"], "required": True,
            "effect": "Sin él no se pueden escribir informes ni dar permisos de lectura de tablas.",
            "how": "Comprueba la conexión y pulsa «Actualizar el contrato de esquema» en la sección SQL Server."})
    try:
        sign_in = auth.mode(env)
    except RuntimeError as exc:
        sign_in = ""
        items.append({"area": "Inicio de sesión", "settings": ["SOFIBOT_AUTH"], "required": True,
                      "effect": str(exc), "how": "Corrígela en .env y reinicia."})
    if sign_in == "entra":
        problem = auth.entra_problem(env)
        if problem:
            items.append({
                "area": "Inicio de sesión con Microsoft Entra ID", "settings": problem[0], "required": True,
                "effect": "Solo pueden entrar las cuentas locales: el botón de Microsoft no aparece hasta "
                          "completarlas." + (f" {problem[1]}" if problem[1] else ""),
                "how": "En Administración → Microsoft Entra ID (los pasos en Microsoft están en esa página), o en "
                       ".env (docs/09-inicio-sesion-entra.md). La dirección pública necesita HTTPS (docs/08-acceso-https.md)."})

    if sign_in in auth.PER_USER and env.get("SOFIBOT_LOCAL_SECRET", "").strip() and identity.local_secret(env) is None:
        items.append({
            "area": "Clave de los tokens", "settings": ["SOFIBOT_LOCAL_SECRET"], "required": False,
            "effect": "La clave puesta en .env no vale, así que no se aceptan tokens de Sofibot: los conectores de "
                      "Claude y Codex y la página Consultas no funcionan.",
            "how": "32 caracteres o más y distinta de los otros tokens, o vacía para que el portal la genere sola: "
                   "python3 -c \"import secrets; print(secrets.token_urlsafe(48))\"."})
    if _status(env, "SOFIBOT_ADMIN_TOKEN", 32) != FILLED:
        items.append({
            "area": "API de administración", "settings": ["SOFIBOT_ADMIN_TOKEN"], "required": False,
            "effect": "La API /api/admin no responde. Esta página no la necesita.",
            "how": "32 caracteres o más, generada como la anterior."})
    return items


def review(env=None, service: str = "portal") -> tuple[list[str], list[str]]:
    """Return (lines to print, problems). Values never appear, except the modes in SHOWN.

    The portal's SQL Server settings may also come from the administration page (db.saved_settings)."""
    if env is None:
        env = os.environ if service == "consultas" else sql_environment()
    lines: list[str] = []
    problems: list[str] = []
    if service == "consultas":
        enabled = env.get("SOFIBOT_QUERY_ENABLED", "").strip() == "1"
        lines.append(f"Servicio de consultas: {'activado' if enabled else 'DESACTIVADO'} (SOFIBOT_QUERY_ENABLED)")
        if not enabled:
            problems.append("SOFIBOT_QUERY_ENABLED debe ser 1")
        _sql(env, lines, problems)
        if env.get("SQLSERVER_USER", "").strip().lower() == "sofibot_lectura":
            problems.append("las consultas usan su propio login (sofibot_consultas), no el del portal")
        local = _local_secret(env, lines, problems)
        lines.append("Entra ID")
        for name in ("ENTRA_TENANT_ID", "ENTRA_CLIENT_ID"):
            status = _status(env, name)
            lines.append(f"  {name:32} {status}")
            if status == MISSING and not local:
                problems.append(f"{name} está vacía (o, solo con cuentas locales, rellena SOFIBOT_LOCAL_SECRET)")
        return lines, problems

    _sql(env, lines, problems)
    lines.append("Portal")
    status = _status(env, "SOFIBOT_ADMIN_TOKEN", 32)
    lines.append(f"  {'SOFIBOT_ADMIN_TOKEN':32} {status}")
    if status != FILLED:
        problems.append("SOFIBOT_ADMIN_TOKEN necesita 32 caracteres o más")
    bind = env.get("SOFIBOT_BIND", "").strip() or "127.0.0.1"
    lines.append(f"  {'SOFIBOT_BIND':32} {bind}")

    try:
        sign_in = auth.mode(env)
    except RuntimeError as exc:
        sign_in = "?"
        problems.append(str(exc))
    lines.append(f"  {'Inicio de sesión (SOFIBOT_AUTH)':32} {sign_in}")
    if sign_in == "basic":
        lines.append(f"  {'SOFIBOT_VIEWER_PASSWORD':32} {_status(env, 'SOFIBOT_VIEWER_PASSWORD')}")
    if sign_in == "entra":
        for name in ("ENTRA_TENANT_ID", "ENTRA_CLIENT_ID", "ENTRA_CLIENT_SECRET", "SOFIBOT_PUBLIC_URL"):
            status = _status(env, name)
            lines.append(f"  {name:32} {status}")
            if status == MISSING:
                problems.append(f"SOFIBOT_AUTH=entra necesita {name}")
        url = env.get("SOFIBOT_PUBLIC_URL", "").strip()
        if url and not url.startswith(("https://", "http://localhost")):
            problems.append("SOFIBOT_PUBLIC_URL debe empezar por https://")
    if sign_in == "none":
        lines.append("  Aviso: sin inicio de sesión, cualquiera que llegue al portal ve todos los informes")
    if sign_in in auth.PER_USER:
        _local_secret(env, lines, problems)

    try:
        code_api = drafts.api_mode(env)
    except drafts.DraftError as exc:
        code_api = "?"
        problems.append(str(exc))
    lines.append(f"  {'API de informes (SOFIBOT_CODE_API)':32} {code_api}")
    if code_api == "token":
        token = env.get("SOFIBOT_API_TOKEN", "").strip()
        ok = len(token) >= 32 and token != env.get("SOFIBOT_ADMIN_TOKEN", "").strip()
        lines.append(f"  {'SOFIBOT_API_TOKEN':32} {FILLED if ok else MISSING + ' o igual al de administración'}")
        if not ok:
            problems.append("SOFIBOT_API_TOKEN necesita 32 caracteres o más y ser distinto de SOFIBOT_ADMIN_TOKEN")
    if code_api in drafts.PER_USER_MODES and sign_in not in auth.PER_USER:
        problems.append(f"SOFIBOT_CODE_API={code_api} necesita también SOFIBOT_AUTH=entra o local")
    queries = bool(env.get("SOFIBOT_QUERY_URL", "").strip())
    lines.append(f"  {'Página Consultas (SOFIBOT_QUERY_URL)':32} {'activada' if queries else 'desactivada'}")
    return lines, problems
