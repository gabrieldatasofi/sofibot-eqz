"""The Claude Desktop extension (mcp-server/sofibot_portal_mcp.py): it signs in to the portal once,
with the person pressing Autorizar, forwards the tools, and later renews its access without the browser."""
import asyncio
import json
from pathlib import Path
import sys
from urllib.parse import parse_qs, urlparse

import anyio
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mcp-server"))
import sofibot_portal_mcp as extension  # noqa: E402
from test_local_accounts import add_account, fresh_failures, local_portal, local_sign_in  # noqa: E402,F401 (fixtures)
from test_mcp_informes import BASE, client  # noqa: E402,F401 (fixture)
from test_pages import csrf  # noqa: E402


class ThroughTestClient(httpx.AsyncBaseTransport):
    """Sends the extension's requests to the portal under test (its own event loop, in another thread)."""

    def __init__(self, client):
        self.client = client

    async def handle_async_request(self, request):
        body = await request.aread()
        headers = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "content-length", "cookie")}
        response = await asyncio.to_thread(self.client.request, request.method, str(request.url),
                                           headers=headers, content=body)
        kept = {k: v for k, v in response.headers.items()
                if k.lower() not in ("content-encoding", "content-length", "transfer-encoding")}
        return httpx.Response(response.status_code, headers=kept, content=response.content)


def approve(client, authorization_url):
    """What the person does in the browser: Sofibot shows the request and they press Autorizar."""
    consent = client.get(authorization_url).headers["location"]
    assert consent.startswith("/oauth/autorizar?solicitud=")
    page = client.get(consent)
    assert page.status_code == 200 and "Claude Desktop" in page.text
    key = parse_qs(urlparse(consent).query)["solicitud"][0]
    back = client.post("/oauth/autorizar", data={"csrf": csrf(page.text), "solicitud": key, "decision": "autorizar"})
    target = urlparse(back.headers["location"])
    assert target.hostname == "127.0.0.1" and target.path == "/callback"
    query = parse_qs(target.query)
    return query["code"][0], query["state"][0]


def run_once(client, folder, opened):
    async def sign_in(url):
        opened.append(url)
        return await asyncio.to_thread(approve, client, url)

    async def scenario():
        bridge = extension.Bridge(BASE, extension.Storage(BASE, folder), sign_in, ThroughTestClient(client))
        async with anyio.create_task_group() as group:
            session = await bridge.remote(group)
            names = {tool.name for tool in (await session.list_tools()).tools}
            schema = await session.call_tool("describe_schema", {})
            bridge.stop.set()
        return names, schema

    return anyio.run(scenario)


def test_extension_signs_in_once_then_renews_without_the_browser(client, tmp_path):  # noqa: F811
    local_sign_in(client)
    opened = []
    names, schema = run_once(client, tmp_path, opened)
    assert len(opened) == 1 and {"describe_schema", "create_draft", "submit_draft"} <= names
    assert not schema.isError and "gold.ventas" in json.dumps(schema.model_dump(mode="json"))
    saved_file = next(tmp_path.glob("portal-*.json"))
    saved = json.loads(saved_file.read_text(encoding="utf-8"))
    assert saved["tokens"]["refresh_token"] and saved["client"]["client_id"]
    assert {tool["name"] for tool in saved["tools"]} == names and "password" not in json.dumps(saved).lower()

    # Next day: the access token has expired; the refresh token renews it, no browser.
    saved["expires_at"] = 0
    saved_file.write_text(json.dumps(saved), encoding="utf-8")
    opened.clear()
    names_again, schema_again = run_once(client, tmp_path, opened)
    assert opened == [] and names_again == names and not schema_again.isError
    renewed = json.loads(saved_file.read_text(encoding="utf-8"))
    assert renewed["tokens"]["refresh_token"] != saved["tokens"]["refresh_token"]  # rotated


def test_extension_needs_the_portal_address():
    import pytest

    with pytest.raises(SystemExit):
        extension.portal_url({})
    assert extension.portal_url({"SOFIBOT_URL": "https://informes.empresa.test/"}) == "https://informes.empresa.test"


def test_connect_page_offers_the_extension_and_the_app_connector(client, monkeypatch, folders):  # noqa: F811
    import io
    import zipfile

    from sofibot_eqz import config

    monkeypatch.setattr(config, "MCP_DIR", folders / "mcp")
    local_sign_in(client)
    page = client.get("/conectar").text
    assert "sofibot-informes.mcpb" not in page  # this installation has no sofibot-mcp.exe
    assert client.get("/descargas/sofibot-informes.mcpb").status_code == 404
    (folders / "mcp" / "dist").mkdir(parents=True)
    (folders / "mcp" / "dist" / "sofibot-mcp.exe").write_bytes(b"MZ fake")
    page = client.get("/conectar").text
    # The questionnaire leads to it (Claude, Windows); the full list below has it once more.
    assert page.count('href="/descargas/sofibot-informes.mcpb"') == 2 and "no está publicado en internet" in page
    quiz, page = page.split('id="todas"')
    assert 'data-next="r_extension"' in quiz and 'data-next="r_no_chatgpt"' in quiz and 'data-node="r_chatgpt"' not in quiz
    assert 'data-node="q_claude_account"' not in quiz  # inside the company's network there are no Claude connectors
    assert page.count('id="no-se-abre"') == 1 and "Arrastra" in page  # Windows without a program for .mcpb
    assert "Añadir conector personalizado" not in page  # localhost: Anthropic's servers cannot reach it
    assert "Conector anterior de Sofibot" in page and 'id="administrador"' not in page and 'id="chatgpt"' not in page
    bundle = zipfile.ZipFile(io.BytesIO(client.get("/descargas/sofibot-informes.mcpb").content))
    manifest = json.loads(bundle.read("manifest.json"))
    assert bundle.read("server/sofibot-mcp.exe") == b"MZ fake"
    assert manifest["server"]["mcp_config"]["args"] == ["portal"]
    assert manifest["server"]["mcp_config"]["env"] == {"SOFIBOT_URL": BASE}
    assert manifest["compatibility"]["platforms"] == ["win32"]
    public = client.get("/conectar", headers={"host": "informes.empresa.test", "x-forwarded-proto": "https"}).text
    quiz, public = public.split('id="todas"')
    assert 'data-node="r_chatgpt"' in quiz and 'data-node="q_claude_listed"' in quiz and 'data-node="r_no_chatgpt"' not in quiz
    assert "Añadir conector personalizado" in public and "https://informes.empresa.test/mcp" in public
    # In a company each person only presses Conectar; the owner of its Claude adds the address once, in another section.
    company = public[public.index('id="claude-desktop"'):public.index('id="claude-personal"')]
    assert "Abrir mis conectores de Claude" in company and "/mcp" not in company and 'href="#administrador"' in company
    admin = public[public.index('<section id="administrador">'):public.index('<section id="desarrollador">')]
    assert "https://informes.empresa.test/mcp" in admin and "Auto-connect" in admin
    # With an https address nothing is downloaded; the extension is only for a portal inside the company's network.
    assert public.index("No se descarga nada") < public.index("solo se abre en la red de la empresa o con VPN")
    assert public.index("solo se abre en la red de la empresa") < public.index('href="/descargas/sofibot-informes.mcpb"')
    assert "https://informes.empresa.test/mcp" in public[public.index('id="chatgpt"'):public.index('id="codex"')]
    assert public.count('id="claude-desktop"') == 1 and "Streamable HTTP" in public


def test_an_administrator_says_sofibot_only_opens_inside_the_company(client, monkeypatch, folders):  # noqa: F811
    """With an https address the page guesses «internet»; inside a company that is wrong, so an administrator says so."""
    from sofibot_eqz import config

    monkeypatch.setattr(config, "MCP_DIR", folders / "mcp")
    (folders / "mcp" / "dist").mkdir(parents=True)
    (folders / "mcp" / "dist" / "sofibot-mcp.exe").write_bytes(b"MZ fake")
    local_sign_in(client)
    company = {"host": "sofibot.empresa.test", "x-forwarded-proto": "https"}
    page = client.get("/conectar", headers=company).text
    assert "se abre desde internet</b> (lo deduce de la dirección)" in page and 'data-node="r_chatgpt"' in page
    admin = client.get("/admin", headers=company).text
    assert 'action="/admin/red"' in admin and "ahora parece que desde internet" in admin
    assert client.post("/admin/red", data={"csrf": "otro", "red": "interna"}).status_code == 403
    wrong = client.post("/admin/red", data={"csrf": csrf(admin), "red": "marte"}, follow_redirects=False)
    assert "elige%20una%20de%20las%20opciones" in wrong.headers["location"]
    saved = client.post("/admin/red", data={"csrf": csrf(admin), "red": "interna"}, follow_redirects=False)
    assert saved.status_code == 303 and saved.headers["location"].startswith("/admin?mensaje=")
    page = client.get("/conectar", headers=company).text
    quiz = page.split('id="todas"')[0]
    assert "solo se abre desde la red de la empresa</b> (como elegiste en Administración)" in page
    assert 'data-node="r_no_chatgpt"' in quiz and 'data-node="r_chatgpt"' not in quiz and 'data-next="r_extension"' in quiz
    assert 'id="chatgpt"' not in page and 'id="administrador"' not in page  # the full list follows the same choice
    checked = client.get("/admin", headers=company).text
    assert 'value="interna" checked' in checked
    client.post("/admin/red", data={"csrf": csrf(checked), "red": ""})
    assert "lo deduce de la dirección" in client.get("/conectar", headers=company).text
