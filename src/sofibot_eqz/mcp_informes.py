"""The portal is the MCP server of functionality 1, writing reports (docs/10-api-informes.md).

An AI assistant on the user's computer (Claude Code, Codex...) connects to <portal>/mcp. Nothing to
install or configure: the first time, the assistant opens the browser on Sofibot's own sign-in page
(local account or Microsoft), the person presses "Autorizar" and the assistant receives a token for
them. The tools are those of the report-code API (/api/code): the Gold schema of the person's
tables, published reports and drafts. No tool returns data or accepts SQL; nothing the assistant
writes is built until a reviewer publishes it.

Authorization follows the MCP specification (OAuth 2.1, with the MCP SDK's handlers):
- /.well-known/oauth-protected-resource[/mcp] and /.well-known/oauth-authorization-server are
  built from the address the client used, so the portal works under any name or port;
- clients register themselves (/oauth/register), but only with redirect addresses on the same
  computer (http://localhost, 127.0.0.1, [::1]), Claude's own address (CLAUDE_CALLBACK, for its
  Connectors), ChatGPT's (CHATGPT_CALLBACK, for its plugins) or listed in SOFIBOT_MCP_REDIRECT_URIS: a link cannot send a person's authorization code to someone else's server;
- /oauth/authorize (PKCE S256 required) sends the person to /oauth/autorizar, a portal page behind
  the normal sign-in, which shows who asks for what; /oauth/token gives the tokens;
- access (1 hour) and refresh (SOFIBOT_LOCAL_TOKEN_DAYS) tokens are signed by Sofibot
  (identity.token_secret) and checked on every use: a local account whose password changed, or a
  person without the Sofibot.Autor role, is refused at once.

Functionality 2 (queries) never goes through here: its MCP lives in the query service.
"""
from contextlib import asynccontextmanager
from html import escape
import json
import logging
import os
import re
import secrets
import threading
import time
from urllib.parse import parse_qs, quote, urlparse

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from mcp.server.auth.handlers.authorize import AuthorizationHandler
from mcp.server.auth.handlers.register import RegistrationHandler
from mcp.server.auth.handlers.token import TokenHandler
from mcp.server.auth.middleware.auth_context import auth_context_var, get_access_token
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.middleware.client_auth import ClientAuthenticator
from mcp.server.auth.provider import (AccessToken, AuthorizationCode, AuthorizationParams, AuthorizeError,
                                      RefreshToken, RegistrationError, TokenError, construct_redirect_uri)
from mcp.server.auth.settings import ClientRegistrationOptions
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from mcp.types import ToolAnnotations
from starlette.requests import Request as StarletteRequest
from starlette.routing import Route

from . import access, auth, config, drafts, identity, ui
from .identity import ROLE_AUTHOR, Identity

log = logging.getLogger("sofibot")
SCOPE = "informes"
PATH = "/mcp"
ACCESS_SECONDS = 3600
AUDIENCE = {"access": "sofibot-mcp", "refresh": "sofibot-mcp-refresh"}
REQUEST_SECONDS, CODE_SECONDS = 10 * 60, 5 * 60
MAX_CLIENTS, MAX_PENDING = 500, 1000
LOOPBACK = ("localhost", "127.0.0.1", "::1")
# Claude's Connectors (claude.ai and Claude Desktop) receive every authorization at this one address.
CLAUDE_CALLBACK = "https://claude.ai/api/mcp/auth_callback"
# ChatGPT's plugins (chatgpt.com and its desktop app): one address, or one per plugin with its own id
# (developers.openai.com/apps-sdk/build/auth).
CHATGPT_CALLBACK = re.compile(r"https://chatgpt\.com/(connector_platform_oauth_redirect|connector/oauth/[A-Za-z0-9_-]{1,128})")
HOST = re.compile(r"[A-Za-z0-9.\-]+(:\d{1,5})?|\[[0-9A-Fa-f:.]+\](:\d{1,5})?")

INSTRUCTIONS = (
    "Sofibot has two separate connectors and THE USER chooses which one to use: 'Sofibot informes' (create reports; "
    "you never see data) and 'Sofibot consultas' (query data; you see the results). Use this connector only when the "
    "user has chosen it in this conversation, by name or unmistakably ('crea un informe en Sofibot' is informes; "
    "'consulta en Sofibot cuánto...' is consultas). If a request could fit either, or the user has not chosen, do not "
    "call any tool: ask first, in the user's language, for example: '¿Quieres que cree un informe en Sofibot (sin ver "
    "los datos) o que consulte los datos ahora?'. Never use both connectors in the same conversation: if the user "
    "wants the other one, ask them to start a new conversation for it. "
    "You write Sofibot reports without ever seeing data: never put in the code values, names or figures seen in a "
    "query or elsewhere; everything is computed by the report's SQL. Start with describe_schema and follow its "
    "report_guide. Create a draft, write generate.py and report.json from the schema, run check_draft until it passes "
    "(static check: no code runs), then submit_draft when the user asks. Everything is done as one Sofibot account, the "
    "one the user authorized: connected_account says which. Before submit_draft, tell the user the account it will be "
    "sent as ('Lo envío a Revisión como Ana'); if it is not the one they want, they must reconnect. A reviewer previews, publishes and builds "
    "every report. Never try to read data by other means.")


def enabled() -> bool:
    """Each person signs in and the report-code API is on for them (the default with entra or local)."""
    try:
        return auth.per_user() and drafts.api_mode() in drafts.PER_USER_MODES
    except (RuntimeError, drafts.DraftError):
        return False


def base_url(request: StarletteRequest) -> str:
    """The address the client used (behind the HTTPS proxy, the one it forwarded)."""
    scheme = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower() or request.url.scheme
    host = request.headers.get("x-forwarded-host", "").split(",")[0].strip() or request.headers.get("host", "")
    if scheme not in ("http", "https") or not HOST.fullmatch(host):
        scheme, host = request.url.scheme, request.url.netloc
    return f"{scheme}://{host}"


# --- Tokens -------------------------------------------------------------------------------

def _issue(kind: str, claims: dict, client_id: str, scopes: list[str]) -> tuple[str, int]:
    import jwt

    secret = identity.token_secret()
    if secret is None:
        raise TokenError("invalid_request", "Sofibot has no key for its tokens yet: restart the portal")
    now = int(time.time())
    expires = now + (ACCESS_SECONDS if kind == "access" else identity.token_days() * 86400)
    payload = {"iss": identity.LOCAL_ISSUER, "aud": AUDIENCE[kind], "sub": claims["sub"], "name": claims.get("name", ""),
               "via": claims["via"], "ver": claims.get("ver"), "cid": client_id, "scope": " ".join(scopes),
               "iat": now, "exp": expires, "jti": secrets.token_urlsafe(12)}
    return jwt.encode(payload, secret, algorithm=identity.LOCAL_ALGORITHM), expires


def _decode(kind: str, token: str) -> dict | None:
    import jwt

    secret = identity.token_secret()
    if secret is None or not token:
        return None
    try:
        return jwt.decode(token, secret, algorithms=[identity.LOCAL_ALGORITHM], audience=AUDIENCE[kind],
                          issuer=identity.LOCAL_ISSUER, leeway=30,
                          options={"require": ["exp", "iat", "sub", "via", "cid"]})
    except jwt.InvalidTokenError:
        return None


def person(claims: dict) -> Identity | None:
    """Who a token belongs to, while it still counts; their roles as they are now."""
    if not enabled():
        return None
    if claims.get("via") == "local":
        account = access.load_local_accounts().get(claims["sub"])
        if account is None or access.pending(account) or account["version"] != claims.get("ver"):
            return None
        return Identity(email=claims["sub"], name=account["nombre"], roles=account["roles"], via="local")
    if claims.get("via") == "entra" and auth.mode() == "entra":
        return Identity(email=claims["sub"], name=claims.get("name", ""), roles=access.roles_of(claims["sub"]))
    return None


class SofibotCode(AuthorizationCode):
    person: dict


class SofibotRefresh(RefreshToken):
    person: dict


# --- OAuth provider (MCP SDK protocol) -----------------------------------------------------

def _this_computer(uri: str) -> bool:
    parsed = urlparse(uri)
    return parsed.scheme == "http" and (parsed.hostname or "") in LOOPBACK


def _allowed_redirect(uri: str) -> bool:
    extra = [u.strip() for u in os.environ.get("SOFIBOT_MCP_REDIRECT_URIS", "").split(",") if u.strip()]
    return (uri == CLAUDE_CALLBACK or CHATGPT_CALLBACK.fullmatch(uri) is not None or uri in extra
            or _this_computer(uri))


class Provider:
    """Registered clients in ajustes/clientes-mcp.json (in memory if it cannot be written); pending
    authorizations and codes in memory, short-lived; tokens self-contained and signed."""

    def __init__(self):
        self.lock = threading.Lock()
        self.clients: dict[str, dict] | None = None
        self.pending: dict[str, dict] = {}
        self.codes: dict[str, SofibotCode] = {}
        self.used_refresh: dict[str, float] = {}

    # Clients
    def _file(self):
        return config.SETTINGS_DIR / "clientes-mcp.json"

    def _loaded(self) -> dict[str, dict]:
        if self.clients is None:
            try:
                data = json.loads(self._file().read_text(encoding="utf-8"))
                self.clients = data if isinstance(data, dict) else {}
            except (OSError, ValueError):
                self.clients = {}
        return self.clients

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        with self.lock:
            data = self._loaded().get(client_id)
        if data is None:
            return None
        try:
            return OAuthClientInformationFull.model_validate(data)
        except ValueError:
            return None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris = [str(uri) for uri in client_info.redirect_uris or []]
        if not uris or not all(_allowed_redirect(uri) for uri in uris):
            log.warning("MCP client refused: %r asks to return to %s", (client_info.client_name or "?")[:80],
                        ", ".join(sorted({repr((urlparse(uri).hostname or "?")[:80]) for uri in uris})) or "no address")
            raise RegistrationError("invalid_redirect_uri",
                                    "Sofibot only sends authorizations to this computer (http://localhost or 127.0.0.1), "
                                    "to Claude's connectors or to ChatGPT's plugins")
        with self.lock:
            clients = self._loaded()
            clients[client_info.client_id] = client_info.model_dump(mode="json", exclude_none=True)
            while len(clients) > MAX_CLIENTS:
                clients.pop(min(clients, key=lambda k: clients[k].get("client_id_issued_at") or 0))
            try:
                self._file().parent.mkdir(parents=True, exist_ok=True)
                temporary = self._file().with_suffix(".tmp")
                temporary.write_text(json.dumps(clients, indent=1), encoding="utf-8")
                os.replace(temporary, self._file())
            except OSError as exc:
                log.warning("MCP clients kept in memory only (ajustes/ not writable: %s): after a restart "
                            "the AI assistants sign in again", exc)
        log.info("MCP client registered: %s (%s)", client_info.client_name or "?", client_info.client_id)

    # Authorization
    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        if params.scopes and set(params.scopes) - {SCOPE}:
            raise AuthorizeError("invalid_scope", f"The only scope is '{SCOPE}'")
        key = secrets.token_urlsafe(24)
        now = time.time()
        with self.lock:
            for old in [k for k, v in self.pending.items() if now - v["at"] > REQUEST_SECONDS]:
                del self.pending[old]
            if len(self.pending) >= MAX_PENDING:
                raise AuthorizeError("temporarily_unavailable", "Too many pending authorizations: try again later")
            self.pending[key] = {"at": now, "client_id": client.client_id, "client_name": client.client_name or "",
                                 "params": params}
        return f"/oauth/autorizar?solicitud={quote(key)}"

    def pending_request(self, key: str) -> dict | None:
        with self.lock:
            found = self.pending.get(key)
        return found if found and time.time() - found["at"] <= REQUEST_SECONDS else None

    def grant(self, key: str, who: dict) -> str | None:
        """The person approved: a single-use code, and the address to send the browser back to."""
        with self.lock:
            found = self.pending.pop(key, None)
            if found is None or time.time() - found["at"] > REQUEST_SECONDS:
                return None
            params: AuthorizationParams = found["params"]
            code = secrets.token_urlsafe(32)
            now = time.time()
            for old in [c for c, v in self.codes.items() if v.expires_at < now]:
                del self.codes[old]
            self.codes[code] = SofibotCode(
                code=code, scopes=params.scopes or [SCOPE], expires_at=now + CODE_SECONDS, client_id=found["client_id"],
                code_challenge=params.code_challenge, redirect_uri=params.redirect_uri,
                redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly, resource=params.resource,
                subject=who["sub"], person=who)
        return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)

    def deny(self, key: str) -> str | None:
        with self.lock:
            found = self.pending.pop(key, None)
        if found is None:
            return None
        params: AuthorizationParams = found["params"]
        return construct_redirect_uri(str(params.redirect_uri), error="access_denied", state=params.state)

    async def load_authorization_code(self, client: OAuthClientInformationFull, authorization_code: str):
        with self.lock:
            code = self.codes.get(authorization_code)
        if code is None or code.client_id != client.client_id or code.expires_at < time.time():
            return None
        return code

    def _tokens(self, who: dict, client_id: str, scopes: list[str]) -> OAuthToken:
        access_token, _ = _issue("access", who, client_id, scopes)
        refresh_token, _ = _issue("refresh", who, client_id, scopes)
        return OAuthToken(access_token=access_token, token_type="Bearer", expires_in=ACCESS_SECONDS,
                          refresh_token=refresh_token, scope=" ".join(scopes))

    async def exchange_authorization_code(self, client: OAuthClientInformationFull, authorization_code: SofibotCode):
        with self.lock:
            if self.codes.pop(authorization_code.code, None) is None:  # single use
                raise TokenError("invalid_grant", "Authorization code already used")
        log.info("MCP authorized: %s for client %s", authorization_code.person["sub"], client.client_name or client.client_id)
        return self._tokens(authorization_code.person, client.client_id, authorization_code.scopes)

    async def load_refresh_token(self, client: OAuthClientInformationFull, refresh_token: str):
        claims = _decode("refresh", refresh_token)
        if claims is None or claims["cid"] != client.client_id or person(claims) is None:
            return None
        with self.lock:
            if claims["jti"] in self.used_refresh:
                return None
        return SofibotRefresh(token=refresh_token, client_id=client.client_id, scopes=claims.get("scope", SCOPE).split(),
                              expires_at=claims["exp"], subject=claims["sub"],
                              person={k: claims.get(k) for k in ("sub", "name", "via", "ver")})

    async def exchange_refresh_token(self, client: OAuthClientInformationFull, refresh_token: SofibotRefresh,
                                     scopes: list[str]):
        claims = _decode("refresh", refresh_token.token) or {}
        now = time.time()
        with self.lock:  # rotation: each refresh token works once (until a restart)
            for old in [j for j, t in self.used_refresh.items() if t < now]:
                del self.used_refresh[old]
            if claims.get("jti") in self.used_refresh:
                raise TokenError("invalid_grant", "Refresh token already used")
            self.used_refresh[claims.get("jti", "")] = float(claims.get("exp", now))
        return self._tokens(refresh_token.person, client.client_id, scopes or refresh_token.scopes)

    async def load_access_token(self, token: str) -> AccessToken | None:
        claims = _decode("access", token)
        if claims is None or person(claims) is None:
            return None
        return AccessToken(token=token, client_id=claims["cid"], scopes=claims.get("scope", SCOPE).split(),
                           expires_at=claims["exp"], subject=claims["sub"], claims=claims)

    async def revoke_token(self, token) -> None:  # not offered (revocation endpoint off)
        return None


provider = Provider()
_registration = RegistrationHandler(provider, ClientRegistrationOptions(enabled=True, valid_scopes=[SCOPE],
                                                                         default_scopes=[SCOPE]))
_authorization = AuthorizationHandler(provider)
_token = TokenHandler(provider, ClientAuthenticator(provider))


def _off() -> JSONResponse:
    return JSONResponse({"error": "not_available", "error_description":
                         "The MCP server needs per-person sign-in (SOFIBOT_AUTH=entra or local) and SOFIBOT_CODE_API on"},
                        404)


def _only_when_enabled(handler):
    async def endpoint(request: StarletteRequest):
        return await handler(request) if enabled() else _off()
    return endpoint


async def resource_metadata(request: StarletteRequest):
    if not enabled():
        return _off()
    base = base_url(request)
    return JSONResponse({"resource": base + PATH, "authorization_servers": [base], "scopes_supported": [SCOPE],
                         "bearer_methods_supported": ["header"], "resource_name": "Sofibot informes"})


async def server_metadata(request: StarletteRequest):
    if not enabled():
        return _off()
    base = base_url(request)
    return JSONResponse({
        "issuer": base, "authorization_endpoint": f"{base}/oauth/authorize", "token_endpoint": f"{base}/oauth/token",
        "registration_endpoint": f"{base}/oauth/register", "scopes_supported": [SCOPE],
        "response_types_supported": ["code"], "grant_types_supported": ["authorization_code", "refresh_token"],
        "token_endpoint_auth_methods_supported": ["client_secret_post", "client_secret_basic", "none"],
        "code_challenge_methods_supported": ["S256"]})


# --- MCP server and its tools --------------------------------------------------------------

server = FastMCP("Sofibot informes", instructions=INSTRUCTIONS, stateless_http=True, json_response=True,
                 streamable_http_path=PATH,
                 # Every request carries a token, so DNS rebinding cannot borrow a browser's session.
                 transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
READ = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
WRITE = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)
DELETE = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)
SEND = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True)


def caller() -> Identity:
    token = get_access_token()
    who = person(token.claims) if token is not None and token.claims else None
    if who is None:
        raise ToolError("Sign-in expired: reconnect the Sofibot connector")
    if ROLE_AUTHOR not in who.roles:
        raise ToolError(f"Your account does not have the {ROLE_AUTHOR} role: ask a Sofibot administrator")
    return who


def run(function, *arguments, action: str = "", who: Identity | None = None, **keywords):
    """A drafts.py function for the caller; refused requests become tool errors with a safe message."""
    try:
        result = function(*arguments, **keywords)
    except drafts.DraftError as exc:
        raise ToolError(str(exc)) from exc
    if action and who is not None:
        log.info("Report code MCP: %s %s by %s", action, arguments[0] if arguments else "", who.email)
    return result


def tables(who: Identity):
    return who.tables(access.load())


@server.tool(annotations=READ)
def connected_account() -> dict:
    """The Sofibot account this connection acts as (the one the user authorized): name, type and permissions.
    Reports are sent to review in its name. To use another, the user reconnects Sofibot signed in with it."""
    return caller().connected_as()


@server.tool(annotations=READ)
def describe_schema() -> dict:
    """Sofibot informes (the user must have chosen it): Gold tables and views of the user's tables
    (columns, types, descriptions) plus report_guide, the steps and API for writing a report. No data."""
    who = caller()
    return {**who.connected_as(), **run(drafts.describe_schema, tables(who), who.email, who.roles)}


@server.tool(annotations=READ)
def list_reports() -> dict:
    """Published reports: slug, name, description and the Gold tables each reads."""
    who = caller()
    return {"reports": drafts.list_reports(tables(who))}


@server.tool(annotations=READ)
def list_drafts() -> dict:
    """Report drafts: slug, name, status (draft, submitted, published, rejected), comment and files."""
    who = caller()
    return {"drafts": drafts.list_drafts(tables(who))}


@server.tool(annotations=WRITE)
def create_draft(slug: str, name: str = "", table: str = "", description: str = "", from_report: bool = False) -> dict:
    """Create a draft from the template (name and main Gold table, e.g. gold.ventas_mes_tienda) or,
    with from_report=true, as a copy of the published report with that slug. slug: lowercase-with-hyphens."""
    who = caller()
    return run(drafts.create_draft, slug, name, table, description, from_report=from_report, actor=who.email,
               tables=tables(who), action="create", who=who)


@server.tool(annotations=READ)
def read_file(slug: str, name: str) -> dict:
    """Read report.json or a Python file (e.g. generate.py) of a draft."""
    who = caller()
    return run(drafts.read_file, slug, name, tables(who))


@server.tool(annotations=WRITE)
def write_file(slug: str, name: str, content: str) -> dict:
    """Write report.json or a Python file (lowercase name) of a draft, replacing it."""
    who = caller()
    return run(drafts.write_file, slug, name, content, actor=who.email, tables=tables(who),
               action=f"write {name} in", who=who)


@server.tool(annotations=DELETE)
def delete_draft(slug: str) -> dict:
    """Delete a draft. Published reports are not affected."""
    who = caller()
    return run(drafts.delete_draft, slug, actor=who.email, tables=tables(who), action="delete", who=who)


@server.tool(annotations=READ)
def check_draft(slug: str) -> dict:
    """Static check: report.json, Python syntax and Gold tables against the schema. Runs no code."""
    who = caller()
    return run(drafts.check_draft, slug, tables(who))


@server.tool(annotations=SEND)
def submit_draft(slug: str) -> dict:
    """Check, then send the draft to a reviewer, who previews and publishes it. Only when the user asks for it."""
    who = caller()
    return {**run(drafts.submit_draft, slug, actor=who.email, tables=tables(who), action="submit", who=who),
            **who.connected_as()}


@server.tool(annotations=READ)
def draft_status(slug: str) -> dict:
    """Status of a draft, who did what and, if rejected, the reviewer's comment. reviewer_view: how the
    reviewer set up the page in Revisión (chart types, sizes, what is hidden), applied when it is published."""
    who = caller()
    return run(drafts.draft_status, slug, tables(who))


_manager: StreamableHTTPSessionManager | None = None


@asynccontextmanager
async def running():
    """Run inside the portal's lifespan: a new session manager each start (stateless, JSON replies)."""
    global _manager
    manager = StreamableHTTPSessionManager(app=server._mcp_server, stateless=True, json_response=True,
                                           security_settings=server.settings.transport_security)
    async with manager.run():
        _manager = manager
        try:
            yield
        finally:
            _manager = None


class Endpoint:
    """/mcp: a valid Sofibot token, or 401 with where to sign in (RFC 9728)."""

    async def __call__(self, scope, receive, send):
        request = StarletteRequest(scope, receive)
        if not enabled():
            return await _off()(scope, receive, send)
        header = request.headers.get("authorization", "")
        token = await provider.load_access_token(header[7:].strip()) if header[:7].lower() == "bearer " else None
        if token is None:
            metadata = f"{base_url(request)}/.well-known/oauth-protected-resource{PATH}"
            response = JSONResponse({"error": "invalid_token", "error_description": "Sign in to Sofibot"}, 401,
                                    headers={"WWW-Authenticate": f'Bearer error="invalid_token", '
                                                                 f'resource_metadata="{metadata}"'})
            return await response(scope, receive, send)
        if _manager is None:
            return await JSONResponse({"error": "starting"}, 503)(scope, receive, send)
        context = auth_context_var.set(AuthenticatedUser(token))
        try:
            await _manager.handle_request(scope, receive, send)
        finally:
            auth_context_var.reset(context)


# Paths outside the portal's session sign-in: each has its own (tokens, client secrets, PKCE).
OPEN_PATHS = (PATH, "/.well-known/oauth-", "/oauth/authorize", "/oauth/token", "/oauth/register")
routes = [
    Route(PATH, Endpoint()),
    Route("/.well-known/oauth-protected-resource", resource_metadata, methods=["GET"]),
    Route(f"/.well-known/oauth-protected-resource{PATH}", resource_metadata, methods=["GET"]),
    Route("/.well-known/oauth-authorization-server", server_metadata, methods=["GET"]),
    Route("/oauth/register", _only_when_enabled(_registration.handle), methods=["POST"]),
    Route("/oauth/authorize", _only_when_enabled(_authorization.handle), methods=["GET", "POST"]),
    Route("/oauth/token", _only_when_enabled(_token.handle), methods=["POST"]),
]


# --- The consent page (behind the portal's normal sign-in) --------------------------------

router = APIRouter(prefix="/oauth")


def _csrf(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = request.session["csrf"] = secrets.token_urlsafe(32)
    return token


def _page(request: Request, title: str, body: str, status: int = 200) -> HTMLResponse:
    return ui.page(request, title, f"<h1>{escape(title)}</h1>{body}", active="conectar", status=status)


def auto_authorize(env=os.environ) -> bool:
    """SOFIBOT_MCP_AUTO_AUTHORIZE=1: a person already signed in to Sofibot is not asked to press Autorizar.
    Off by default: the page shows who asks for what before an AI may act in the person's name."""
    return env.get("SOFIBOT_MCP_AUTO_AUTHORIZE", "").strip() == "1"


def _claims(request: Request, who) -> dict:
    session_user = request.session.get("user") or {}
    return {"sub": who.email, "name": who.name, "via": who.via, "ver": session_user.get("v") if who.via == "local" else None}


@router.get("/autorizar", response_class=HTMLResponse)
def consent(request: Request, solicitud: str = ""):
    found = provider.pending_request(solicitud) if enabled() else None
    if found is None:
        return _page(request, "Autorización caducada", ui.notice(
            "Esta petición ya no es válida: vuelve a conectar Sofibot desde tu IA."), 400)
    who = ui.user(request)
    if who is None or ROLE_AUTHOR not in who.roles:
        return _page(request, "Sin permiso para crear informes", ui.notice(
            f"Tu usuario no tiene el rol {ROLE_AUTHOR}: pide a un administrador de Sofibot que te lo dé."), 403)
    back = str(found["params"].redirect_uri)
    if auto_authorize() and _this_computer(back):  # outside this computer the person always decides
        target = provider.grant(solicitud, _claims(request, who))
        if target is not None:
            log.info("MCP authorized automatically (SOFIBOT_MCP_AUTO_AUTHORIZE): %s, client %s",
                     who.email, found["client_name"] or "-")
            return RedirectResponse(target, 303)
    target = urlparse(back)
    place = (f"este equipo ({target.hostname or ''}:{target.port or ''})" if _this_computer(back)
             else f"{target.hostname or ''}, en internet. Autoriza solo si acabas de pulsar Conectar en tu IA")
    name = found["client_name"] or "Un asistente de IA"
    token = escape(_csrf(request))
    body = f"""<p><b>{escape(name)}</b> quiere usar <b>Sofibot informes</b> con tu cuenta
<b>{escape(who.name or who.email)}</b>{' (cuenta local)' if who.via == "local" else ''}.</p>
<ul><li>Ver la estructura de tus tablas Gold (columnas, tipos y descripciones): <b>nunca datos</b>.</li>
<li>Ver los informes publicados y crear, escribir y enviar a revisión borradores de informes.</li></ul>
<p class="meta">La autorización vuelve a {escape(place)}.
Dura mientras uses el conector; deja de valer si cambias tu contraseña o te quitan el rol.</p>
<form method="post" action="/oauth/autorizar" class="actions"><input type="hidden" name="csrf" value="{token}">
<input type="hidden" name="solicitud" value="{escape(solicitud)}">
<button class="primary" name="decision" value="autorizar">Autorizar</button>
<button name="decision" value="cancelar">Cancelar</button></form>"""
    return _page(request, "Conectar tu IA con Sofibot", body)


@router.post("/autorizar")
async def decide(request: Request):
    fields = parse_qs((await request.body()).decode("utf-8", "replace"), keep_blank_values=True)
    field = lambda name: (fields.get(name) or [""])[0]  # noqa: E731
    expected = request.session.get("csrf", "")
    if not expected or not secrets.compare_digest(field("csrf").encode(), expected.encode()):
        return _page(request, "Formulario caducado", ui.notice("Vuelve a conectar Sofibot desde tu IA."), 403)
    key = field("solicitud")
    if not enabled() or provider.pending_request(key) is None:
        return _page(request, "Autorización caducada", ui.notice("Vuelve a conectar Sofibot desde tu IA."), 400)
    if field("decision") != "autorizar":
        return RedirectResponse(provider.deny(key) or "/conectar", 303)
    who = ui.user(request)
    if who is None or ROLE_AUTHOR not in who.roles:
        return _page(request, "Sin permiso para crear informes", ui.notice(
            f"Tu usuario no tiene el rol {ROLE_AUTHOR}."), 403)
    target = provider.grant(key, _claims(request, who))
    if target is None:
        return _page(request, "Autorización caducada", ui.notice("Vuelve a conectar Sofibot desde tu IA."), 400)
    return RedirectResponse(target, 303)
