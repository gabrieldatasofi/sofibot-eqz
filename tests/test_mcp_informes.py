"""The portal as the MCP server of functionality 1 (mcp_informes.py): the whole OAuth flow an AI
client such as Claude Code follows, then its tools; never data."""
import base64
import hashlib
import json
import secrets
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from sofibot_eqz import access, identity
from test_local_accounts import add_account, fresh_failures, local_portal, local_sign_in  # noqa: F401 (fixtures)
from test_pages import csrf

BASE = "https://localhost:8080"
REDIRECT = "http://127.0.0.1:33418/callback"
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json",
               "MCP-Protocol-Version": "2025-06-18"}


@pytest.fixture
def client(local_portal):  # noqa: F811
    from sofibot_eqz.server import app

    with TestClient(app, base_url=BASE, follow_redirects=False) as running:  # starts the MCP session manager
        yield running


def register(client, redirect=REDIRECT):
    return client.post("/oauth/register", json={
        "redirect_uris": [redirect], "client_name": "Claude Code", "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"]})


def pkce():
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def authorize(client, client_id, challenge, state="estado-1"):
    response = client.get("/oauth/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": REDIRECT, "code_challenge": challenge,
        "code_challenge_method": "S256", "state": state, "scope": "informes"})
    assert response.status_code == 302, response.text
    return response.headers["location"]


def connect(client, name="sofibot.admin"):
    """What Claude Code does the first time, with the person approving in the browser."""
    client_id = register(client).json()["client_id"]
    verifier, challenge = pkce()
    consent = authorize(client, client_id, challenge)
    assert consent.startswith("/oauth/autorizar?solicitud=")
    assert client.get(consent).headers["location"].startswith("/auth/login")  # the person signs in first
    local_sign_in(client, name=name, next_path=consent)
    page = client.get(consent)
    assert page.status_code == 200 and "Claude Code" in page.text and "nunca datos" in page.text
    key = parse_qs(urlparse(consent).query)["solicitud"][0]
    back = client.post("/oauth/autorizar", data={"csrf": csrf(page.text), "solicitud": key, "decision": "autorizar"})
    assert back.status_code == 303
    target = urlparse(back.headers["location"])
    assert f"{target.scheme}://{target.netloc}{target.path}" == REDIRECT
    query = parse_qs(target.query)
    assert query["state"] == ["estado-1"]
    tokens = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": query["code"][0],
                                               "redirect_uri": REDIRECT, "client_id": client_id,
                                               "code_verifier": verifier})
    assert tokens.status_code == 200, tokens.text
    return client_id, query["code"][0], verifier, tokens.json()


def rpc(client, token, method, params=None, number=1):
    return client.post("/mcp", headers={**MCP_HEADERS, "Authorization": f"Bearer {token}"},
                       json={"jsonrpc": "2.0", "id": number, "method": method, "params": params or {}})


def test_without_a_token_the_client_learns_where_to_sign_in(client):
    response = client.post("/mcp", headers=MCP_HEADERS, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert response.status_code == 401
    assert f'resource_metadata="{BASE}/.well-known/oauth-protected-resource/mcp"' in response.headers["www-authenticate"]
    resource = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert resource["resource"] == f"{BASE}/mcp" and resource["authorization_servers"] == [BASE]
    server = client.get("/.well-known/oauth-authorization-server").json()
    assert server["issuer"] == BASE and server["authorization_endpoint"] == f"{BASE}/oauth/authorize"
    assert server["code_challenge_methods_supported"] == ["S256"]
    # The address follows the one the client used, also behind the HTTPS proxy.
    other = client.get("/.well-known/oauth-protected-resource", headers={"host": "informes.empresa.test",
                                                                         "x-forwarded-proto": "https"}).json()
    assert other["resource"] == "https://informes.empresa.test/mcp"


def test_only_clients_on_this_computer_can_register(client):
    assert register(client).status_code == 201
    assert register(client, "http://localhost:5555/cb").status_code == 201
    assert register(client, "https://claude.ai/api/mcp/auth_callback").status_code == 201  # Claude's Connectors
    for other in ("https://claude.ai/otra", "https://claude.ai.example/api/mcp/auth_callback"):
        assert register(client, other).status_code == 400
    refused = register(client, "https://otro-servidor.example/cb")
    assert refused.status_code == 400 and refused.json()["error"] == "invalid_redirect_uri"


def test_full_flow_then_tools_work_and_never_return_data(client):
    client_id, code, verifier, tokens = connect(client)
    assert tokens["token_type"].lower() == "bearer" and tokens["scope"] == "informes"
    # The code works once.
    again = client.post("/oauth/token", data={"grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT,
                                              "client_id": client_id, "code_verifier": verifier})
    assert again.status_code == 400
    access_token = tokens["access_token"]
    started = rpc(client, access_token, "initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                                        "clientInfo": {"name": "pruebas", "version": "1"}})
    assert started.status_code == 200 and started.json()["result"]["serverInfo"]["name"] == "Sofibot informes"
    names = {tool["name"] for tool in rpc(client, access_token, "tools/list", number=2).json()["result"]["tools"]}
    assert {"describe_schema", "create_draft", "write_file", "check_draft", "submit_draft"} <= names
    assert not {"run_query", "build", "preview"} & names
    schema = rpc(client, access_token, "tools/call", {"name": "describe_schema", "arguments": {}}, 3).json()["result"]
    assert not schema.get("isError") and "gold.ventas" in json.dumps(schema)
    # The assistant knows the account it acts as, to tell the person before sending a report.
    account = rpc(client, access_token, "tools/call", {"name": "connected_account", "arguments": {}}, 6).json()["result"]
    who = json.loads(account["content"][0]["text"])["connected_as"]
    assert who["account"] and who["type"] == "cuenta local de Sofibot" and "Crear informes" in who["can"]
    assert json.loads(schema["content"][0]["text"])["connected_as"] == who
    created = rpc(client, access_token, "tools/call", {"name": "create_draft", "arguments": {
        "slug": "ventas-mcp", "name": "Ventas MCP", "table": "gold.ventas"}}, 4).json()["result"]
    assert not created.get("isError"), created
    drafts = rpc(client, access_token, "tools/call", {"name": "list_drafts", "arguments": {}}, 5).json()["result"]
    assert "ventas-mcp" in json.dumps(drafts)


def test_refresh_tokens_rotate(client):
    client_id, _, _, tokens = connect(client)
    renewed = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
                                                "client_id": client_id})
    assert renewed.status_code == 200 and renewed.json()["access_token"] != tokens["access_token"]
    reused = client.post("/oauth/token", data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"],
                                               "client_id": client_id})
    assert reused.status_code == 400


def test_a_password_change_or_losing_the_role_stops_the_connector(client):
    _, _, _, tokens = connect(client)
    assert rpc(client, tokens["access_token"], "tools/list").status_code == 200
    accounts = {n: dict(a) for n, a in access.read_local_accounts().items()}
    accounts["sofibot.admin"]["version"] += 1  # what  sofibot local-account passwd / revoke  do
    access.save_local_accounts(accounts)
    assert rpc(client, tokens["access_token"], "tools/list").status_code == 401


def test_without_the_author_role_the_tools_refuse(client):
    _, _, _, tokens = connect(client)
    add_account(roles=["Ventas"])  # same account, now without Sofibot.Autor (version unchanged)
    result = rpc(client, tokens["access_token"], "tools/call", {"name": "describe_schema", "arguments": {}}).json()
    assert result["result"]["isError"] and "Sofibot.Autor" in json.dumps(result)


def test_consent_page_needs_the_author_role(client):
    add_account(name="ana", roles=["Ventas"])
    client_id = register(client).json()["client_id"]
    consent = authorize(client, client_id, pkce()[1])
    local_sign_in(client, name="ana", next_path=consent)
    assert client.get(consent).status_code == 403


def test_cancel_sends_access_denied(client):
    client_id = register(client).json()["client_id"]
    consent = authorize(client, client_id, pkce()[1])
    local_sign_in(client, next_path=consent)
    page = client.get(consent)
    key = parse_qs(urlparse(consent).query)["solicitud"][0]
    back = client.post("/oauth/autorizar", data={"csrf": csrf(page.text), "solicitud": key, "decision": "cancelar"})
    assert parse_qs(urlparse(back.headers["location"]).query)["error"] == ["access_denied"]


def test_off_without_per_person_sign_in_or_with_the_api_off(client, monkeypatch):
    monkeypatch.setenv("SOFIBOT_CODE_API", "off")
    assert client.post("/mcp", headers=MCP_HEADERS, json={}).status_code == 404
    assert client.get("/.well-known/oauth-authorization-server").status_code == 404
    assert register(client).status_code == 404


def test_the_token_key_is_generated_when_not_configured(folders, monkeypatch):
    monkeypatch.delenv("SOFIBOT_LOCAL_SECRET", raising=False)
    assert identity.token_secret() is None
    assert identity.ensure_token_secret() is True
    key = identity.token_secret()
    assert key and len(key) >= 32 and (folders / "acceso" / identity.GENERATED_SECRET).is_file()
    assert identity.ensure_token_secret() is False and identity.token_secret() == key
    monkeypatch.setenv("SOFIBOT_LOCAL_SECRET", "e" * 40)  # .env wins
    assert identity.token_secret() == "e" * 40


def test_report_api_is_on_by_default_with_per_person_sign_in():
    from sofibot_eqz import drafts

    assert drafts.api_mode({"SOFIBOT_AUTH": "local"}) == "local"
    assert drafts.api_mode({"SOFIBOT_AUTH": "entra"}) == "local"  # both accept both kinds of token
    assert drafts.api_mode({}) == "local"  # no .env at all: local accounts, so each author can connect their AI
    assert drafts.api_mode({"SOFIBOT_AUTH": "none"}) == drafts.api_mode({"SOFIBOT_VIEWER_PASSWORD": "x"}) == "off"
    assert drafts.api_mode({"SOFIBOT_AUTH": "local", "SOFIBOT_CODE_API": "off"}) == "off"


def test_auto_authorize_skips_the_page_only_when_turned_on(client, monkeypatch):
    client_id = register(client).json()["client_id"]
    local_sign_in(client)
    _, challenge = pkce()
    consent = authorize(client, client_id, challenge)
    assert client.get(consent).status_code == 200  # off by default: the person sees who asks for what
    monkeypatch.setenv("SOFIBOT_MCP_AUTO_AUTHORIZE", "1")
    consent = authorize(client, client_id, challenge, state="estado-2")
    back = client.get(consent)
    assert back.status_code == 303
    target = urlparse(back.headers["location"])
    assert f"{target.scheme}://{target.netloc}{target.path}" == REDIRECT
    assert parse_qs(target.query)["state"] == ["estado-2"] and parse_qs(target.query)["code"]


@pytest.mark.parametrize("uri", [
    "https://chatgpt.com.otro.test/connector/oauth/abc", "http://chatgpt.com/connector/oauth/abc",
    "https://chatgpt.com/connector/oauth/", "https://chatgpt.com/connector/oauth/abc/../../otra",
    "https://chatgpt.com/connector/oauth/abc?next=https://otro.test", "https://chatgpt.com/otra",
    "https://otro@chatgpt.com/connector/oauth/abc", "https://claude.ai/otra"])
def test_only_the_exact_addresses_of_claude_and_chatgpt(client, uri):
    assert register(client, uri).status_code == 400


@pytest.mark.parametrize("callback, host", [
    ("https://claude.ai/api/mcp/auth_callback", "claude.ai"),
    ("https://chatgpt.com/connector/oauth/Xu-uHA_zz9", "chatgpt.com"),
    ("https://chatgpt.com/connector_platform_oauth_redirect", "chatgpt.com")])
def test_connectors_on_the_internet_always_ask_the_person(client, monkeypatch, callback, host):
    """The authorization leaves this computer: never automatic, and the page says where it goes."""
    monkeypatch.setenv("SOFIBOT_MCP_AUTO_AUTHORIZE", "1")
    client_id = register(client, callback).json()["client_id"]
    local_sign_in(client)
    verifier, challenge = pkce()
    consent = client.get("/oauth/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": callback,
        "code_challenge": challenge, "code_challenge_method": "S256", "state": "s", "scope": "informes"}).headers["location"]
    page = client.get(consent)
    assert page.status_code == 200 and f"{host}, en internet" in page.text
    key = parse_qs(urlparse(consent).query)["solicitud"][0]
    back = client.post("/oauth/autorizar", data={"csrf": csrf(page.text), "solicitud": key, "decision": "autorizar"})
    assert back.headers["location"].startswith(callback + "?")
    code = parse_qs(urlparse(back.headers["location"]).query)["code"][0]
    tokens = client.post("/oauth/token", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": callback,
        "client_id": client_id, "code_verifier": verifier})
    assert tokens.status_code == 200 and tokens.json()["refresh_token"]
