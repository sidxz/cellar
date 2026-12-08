"""Infisical secret store: log in as the machine identity, renew a rejected token."""

import json

import httpx
import pytest
import respx

from cellar.domain.shared.errors import ValidationError
from cellar.infrastructure.di._core import _build_secret_provider
from cellar.infrastructure.secrets.infisical_provider import InfisicalSecretProvider

BASE = "http://infisical.test"
LOGIN = f"{BASE}/api/v1/auth/universal-auth/login"
SECRET = f"{BASE}/api/v3/secrets/raw/WS_1_CDD_VAULT"


def _token(value: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "accessToken": value,
            "expiresIn": 2592000,
            "accessTokenMaxTTL": 2592000,
            "tokenType": "Bearer",
        },
    )


def _secret(value: str) -> httpx.Response:
    return httpx.Response(
        200, json={"secret": {"secretKey": "WS_1_CDD_VAULT", "secretValue": value}}
    )


def _provider() -> InfisicalSecretProvider:
    return InfisicalSecretProvider(
        base_url=BASE, client_id="cid", client_secret="csecret", project_id="proj"
    )


@respx.mock
async def test_first_read_logs_in_with_client_credentials():
    login = respx.post(LOGIN).mock(return_value=_token("tok-1"))
    read = respx.get(SECRET).mock(return_value=_secret("vault-key"))

    assert await _provider().get_secret("ws-1:cdd_vault") == "vault-key"
    assert json.loads(login.calls[0].request.content) == {
        "clientId": "cid",
        "clientSecret": "csecret",
    }
    assert read.calls[0].request.headers["Authorization"] == "Bearer tok-1"


@respx.mock
async def test_expired_token_is_renewed_and_the_read_retried():
    login = respx.post(LOGIN).mock(side_effect=[_token("tok-old"), _token("tok-new")])

    def by_token(request: httpx.Request) -> httpx.Response:
        if request.headers["Authorization"] == "Bearer tok-new":
            return _secret("vault-key")
        # What Infisical answers once a 30-day access token has lapsed
        return httpx.Response(403, json={"message": "Token expired"})

    respx.get(SECRET).mock(side_effect=by_token)

    assert await _provider().get_secret("ws-1:cdd_vault") == "vault-key"
    assert login.call_count == 2


@respx.mock
async def test_rejected_login_reads_as_missing_secret():
    respx.post(LOGIN).mock(return_value=httpx.Response(401, json={"message": "Invalid"}))
    assert await _provider().get_secret("ws-1:cdd_vault") is None


@respx.mock
async def test_set_secret_creates_a_missing_secret_on_one_login():
    login = respx.post(LOGIN).mock(return_value=_token("tok-1"))
    update = respx.patch(SECRET).mock(return_value=httpx.Response(404))
    create = respx.post(SECRET).mock(return_value=httpx.Response(200, json={}))

    await _provider().set_secret("ws-1:cdd_vault", "vault-key")

    assert login.call_count == 1
    assert update.calls[0].request.headers["Authorization"] == "Bearer tok-1"
    assert json.loads(create.calls[0].request.content)["secretValue"] == "vault-key"


@respx.mock
async def test_secret_store_is_built_from_client_credentials(monkeypatch):
    monkeypatch.delenv("INFISICAL_TOKEN", raising=False)
    monkeypatch.setenv("INFISICAL_BASE_URL", BASE)
    monkeypatch.setenv("INFISICAL_CLIENT_ID", "cid")
    monkeypatch.setenv("INFISICAL_CLIENT_SECRET", "csecret")
    monkeypatch.setenv("INFISICAL_PROJECT_ID", "proj")
    respx.post(LOGIN).mock(return_value=_token("tok-1"))
    respx.get(SECRET).mock(return_value=_secret("vault-key"))

    assert await _build_secret_provider().get_secret("ws-1:cdd_vault") == "vault-key"


@respx.mock
async def test_delete_names_the_project_in_a_json_body():
    """Infisical answers 422 to a delete whose project is only in the query string."""
    respx.post(LOGIN).mock(return_value=_token("tok-1"))

    def infisical(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        ok = body.get("workspaceId") == "proj" and body.get("environment") == "dev"
        return httpx.Response(200 if ok else 422, json={})

    deleted = respx.delete(SECRET).mock(side_effect=infisical)

    await _provider().delete_secret("ws-1:cdd_vault")

    assert deleted.call_count == 1


# Each would reach an address other than the caller's own secret if it got into the URL.
OUTSIDE_NAMES = [
    "ws-1:x/../WS_2_CDD_VAULT",
    "ws-1:x/%2e%2e/WS_2_CDD_VAULT",
    "ws-1:x/../../../../status",
    "ws-1:cdd_vault?environment=prod",
    "ws-1:cdd_vault#",
    "ws-1:x\\..\\WS_2_CDD_VAULT",
    "ws-1:cdd vault",
    "ws-1:cdd_vault\n",
    "ws-1:cdd_va\u0131lt",
    "",
]


def _answer_everything() -> respx.Route:
    """Any request at all would succeed, so only the provider can stop it."""
    respx.post(LOGIN).mock(return_value=_token("tok-1"))
    return respx.route(host="infisical.test").mock(return_value=_secret("someone-elses-key"))


@respx.mock
@pytest.mark.parametrize("key", OUTSIDE_NAMES)
async def test_a_name_that_leaves_its_slot_reads_as_missing(key):
    store = _answer_everything()
    assert await _provider().get_secret(key) is None
    assert store.call_count == 0


@respx.mock
@pytest.mark.parametrize("key", OUTSIDE_NAMES)
async def test_a_name_that_leaves_its_slot_is_never_written(key):
    store = _answer_everything()
    with pytest.raises(ValidationError):
        await _provider().set_secret(key, "attacker-value")
    assert store.call_count == 0


@respx.mock
@pytest.mark.parametrize("key", OUTSIDE_NAMES)
async def test_a_name_that_leaves_its_slot_deletes_nothing(key):
    """No error either: the saved row with the bad name must stay removable."""
    store = _answer_everything()
    await _provider().delete_secret(key)
    assert store.call_count == 0
