"""Claude Desktop extension: the portal's MCP server for writing reports (<portal>/mcp), on this computer.

Claude Desktop starts local MCP servers (stdio); the portal is an HTTP MCP server with its own
sign-in (OAuth 2.1, the same one Claude Code and Codex use). This bridge forwards Claude's requests
to <SOFIBOT_URL>/mcp. The first time it opens the browser: the person signs in to Sofibot and
presses Autorizar. After that it renews its access by itself.

It keeps, in %USERPROFILE%\\.sofibot\\portal-<id>.json and only on this computer: the tokens Sofibot
issued to it, its registration and the list of tools. Never a password, never data.

    sofibot-mcp.exe portal        (SOFIBOT_URL = https://<portal>)

The portal packs it with sofibot-mcp.exe as sofibot-informes.mcpb ("Conectar tu IA").
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import socket
import sys
import threading
import time
import webbrowser
from collections.abc import Awaitable, Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import anyio
import httpx
from mcp import ClientSession, types
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server
from mcp.shared.auth import OAuthClientInformationFull, OAuthClientMetadata, OAuthMetadata, OAuthToken

log = logging.getLogger("sofibot-portal")
WAIT_SECONDS = 300  # to sign in and press Autorizar
INSTRUCTIONS = ("You write Sofibot reports without ever seeing data. Start with describe_schema and follow its "
                "report_guide. A reviewer previews, publishes and builds every report.")
SignIn = Callable[[str], Awaitable[tuple[str, str | None]]]


def portal_url(env=os.environ) -> str:
    url = env.get("SOFIBOT_URL", "").strip().rstrip("/")
    parsed = urlparse(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise SystemExit("SOFIBOT_URL: falta la dirección del portal de Sofibot (https://...).")
    return url


class Storage:
    """Tokens, registration, callback port and tool list, per portal, in ~/.sofibot (TokenStorage of the SDK)."""

    def __init__(self, url: str, folder: Path | None = None):
        name = hashlib.sha256(url.encode()).hexdigest()[:12]
        self.path = (folder or Path.home() / ".sofibot") / f"portal-{name}.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}
        self.data["url"] = url

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
        os.replace(temporary, self.path)

    async def get_tokens(self) -> OAuthToken | None:
        saved = self.data.get("tokens")
        if not saved:
            return None
        tokens = OAuthToken.model_validate(saved)
        if self.data.get("expires_at", 0) <= time.time() + 60:
            # Expired: without an access token the SDK renews it with the refresh token, no browser.
            tokens = tokens.model_copy(update={"access_token": ""})
        return tokens

    async def set_tokens(self, tokens: OAuthToken) -> None:
        self.data["tokens"] = tokens.model_dump(mode="json", exclude_none=True)
        self.data["expires_at"] = time.time() + (tokens.expires_in or 3600)
        self.save()

    async def get_client_info(self) -> OAuthClientInformationFull | None:
        saved = self.data.get("client")
        return OAuthClientInformationFull.model_validate(saved) if saved else None

    async def set_client_info(self, client_info: OAuthClientInformationFull) -> None:
        self.data["client"] = client_info.model_dump(mode="json", exclude_none=True)
        self.save()

    def callback_port(self) -> int:
        """The registered address is http://127.0.0.1:<port>/callback: keep the port while it is free."""
        port = self.data.get("port")
        if isinstance(port, int) and _free(port):
            return port
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.data.update(port=port)
        self.data.pop("client", None)  # registered with the old address: register again
        self.save()
        return port


def _free(port: int) -> bool:
    with socket.socket() as probe:
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


PAGE = """<!doctype html><html lang="es"><meta charset="utf-8"><title>Sofibot</title>
<body style="font-family:Roboto,Arial,sans-serif;color:#2C3968;text-align:center;padding-top:15vh">
<h1>{title}</h1><p>{text}</p></body></html>"""


def browser_sign_in(port: int) -> SignIn:
    """Opens the browser at Sofibot and waits for it to come back to http://127.0.0.1:<port>/callback."""

    async def sign_in(authorization_url: str) -> tuple[str, str | None]:
        result: dict[str, str | None] = {}
        done = threading.Event()

        class Callback(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                target = urlparse(self.path)
                if target.path != "/callback":
                    self.send_error(404)
                    return
                query = parse_qs(target.query)
                result.update({key: (query.get(key) or [None])[0] for key in ("code", "state", "error")})
                ok = bool(result.get("code"))
                page = PAGE.format(title="Listo" if ok else "No autorizado",
                                   text="Ya puedes cerrar esta pestaña y volver a Claude." if ok else
                                   "Sofibot no ha dado acceso. Puedes cerrar esta pestaña.")
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                done.set()

            def log_message(self, *args):  # nothing about the request on the console
                pass

        listener = HTTPServer(("127.0.0.1", port), Callback)
        threading.Thread(target=listener.serve_forever, daemon=True).start()
        try:
            log.info("Abriendo el navegador para iniciar sesión en Sofibot")
            if not webbrowser.open(authorization_url):
                log.info("Abre esta dirección en el navegador: %s", authorization_url)
            if not await asyncio.to_thread(done.wait, WAIT_SECONDS):
                raise RuntimeError("No se ha autorizado a tiempo en Sofibot.")
        finally:
            listener.shutdown()
            listener.server_close()
        if not result.get("code"):
            raise RuntimeError("Sofibot no ha dado acceso (se canceló la autorización).")
        return result["code"], result.get("state")

    return sign_in


class Bridge:
    """One connection to the portal, opened in the background and reused for every request."""

    def __init__(self, url: str, storage: Storage | None = None, sign_in: SignIn | None = None,
                 transport: httpx.AsyncBaseTransport | None = None):
        self.url, self.storage, self.transport = url, storage or Storage(url), transport
        self.sign_in = sign_in
        self.session: ClientSession | None = None
        self.error: str | None = None
        self.ready = anyio.Event()
        self.stop = anyio.Event()
        self.running = False

    def provider(self) -> OAuthClientProvider:
        port = self.storage.callback_port()
        redirect_handler_url: dict[str, str] = {}

        async def remember(url: str) -> None:
            redirect_handler_url["url"] = url

        sign_in = self.sign_in or browser_sign_in(port)

        async def callback() -> tuple[str, str | None]:
            return await sign_in(redirect_handler_url["url"])

        metadata = OAuthClientMetadata(
            client_name="Claude Desktop (extensión de Sofibot)", redirect_uris=[f"http://127.0.0.1:{port}/callback"],
            token_endpoint_auth_method="none", grant_types=["authorization_code", "refresh_token"],
            response_types=["code"], scope="informes")
        return OAuthClientProvider(self.url + "/mcp", metadata, self.storage, redirect_handler=remember,
                                   callback_handler=callback, timeout=WAIT_SECONDS)

    async def keep(self) -> None:
        """Opens the connection and holds it until the bridge stops."""
        self.running = True
        try:
            provider = self.provider()
            async with httpx.AsyncClient(auth=provider, transport=self.transport, follow_redirects=True,
                                         timeout=httpx.Timeout(30, read=WAIT_SECONDS + 60)) as http:
                # Where to renew the access (/oauth/token): the SDK only learns it in a full sign-in, and
                # after a restart it would guess /token. Read it from the portal first (public, no token).
                found = await http.get(self.url + "/.well-known/oauth-authorization-server", auth=None)
                if found.status_code == 200:
                    provider.context.oauth_metadata = OAuthMetadata.model_validate(found.json())
                async with streamable_http_client(self.url + "/mcp", http_client=http) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        started = await session.initialize()
                        tools = await session.list_tools()
                        self.storage.data["instructions"] = started.instructions or INSTRUCTIONS
                        self.storage.data["tools"] = [tool.model_dump(mode="json", exclude_none=True)
                                                      for tool in tools.tools]
                        self.storage.save()
                        self.session, self.error = session, None
                        self.ready.set()
                        await self.stop.wait()
        except Exception as problem:  # noqa: BLE001 - told to the person in Claude, then retried
            log.warning("Sin conexión con Sofibot: %s", problem)
            self.error = f"No se ha podido conectar con Sofibot en {self.url}: {problem}"
        finally:
            self.session, self.running = None, False
            self.ready.set()

    async def remote(self, group: anyio.abc.TaskGroup) -> ClientSession:
        if self.session is None:
            if not self.running:
                self.ready = anyio.Event()
                group.start_soon(self.keep)
            with anyio.move_on_after(WAIT_SECONDS + 30):
                await self.ready.wait()
        if self.session is None:
            raise RuntimeError(self.error or "Sofibot no responde todavía. Vuelve a intentarlo.")
        return self.session

    def cached_tools(self) -> list[types.Tool]:
        return [types.Tool.model_validate(tool) for tool in self.storage.data.get("tools", [])]


def build_server(bridge: Bridge, group: anyio.abc.TaskGroup) -> Server:
    server = Server("sofibot-informes", instructions=bridge.storage.data.get("instructions") or INSTRUCTIONS)

    @server.list_tools()
    async def list_tools() -> list[types.Tool]:
        if bridge.session is None and bridge.cached_tools():
            return bridge.cached_tools()  # answer at once; the connection keeps opening behind
        return (await (await bridge.remote(group)).list_tools()).tools

    @server.call_tool(validate_input=False)  # the portal validates
    async def call_tool(name: str, arguments: dict) -> types.CallToolResult:
        try:
            session = await bridge.remote(group)
        except RuntimeError as problem:
            return types.CallToolResult(content=[types.TextContent(type="text", text=str(problem))], isError=True)
        return await session.call_tool(name, arguments)

    return server


async def serve(url: str) -> None:
    bridge = Bridge(url)
    async with anyio.create_task_group() as group:
        group.start_soon(bridge.keep)  # the first time, this opens the browser right after installing
        server = build_server(bridge, group)
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())
        bridge.stop.set()
        group.cancel_scope.cancel()


def main() -> int:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")  # stdout is the MCP channel
    anyio.run(serve, portal_url())
    return 0


if __name__ == "__main__":
    sys.exit(main())
