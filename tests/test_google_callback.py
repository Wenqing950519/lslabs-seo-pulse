"""Every way the Google sign-in callback can end: the page or redirect it returns, the
sign-in event it records, what it asks Google for, and the code it hands back."""
import asyncio
import time
from unittest.mock import Mock
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pytest
from cryptography.fernet import Fernet

from seo_pulse_mcp import auth
from seo_pulse_mcp.auth import AccessPolicy, StatelessOAuthProvider, TokenCodec

PUBLIC = "https://pulse.example.test"
REDIRECT = "https://chatgpt.com/connector_platform_oauth_redirect"
READ = ("https://www.googleapis.com/auth/webmasters.readonly "
        "https://www.googleapis.com/auth/analytics.readonly")
CODEC = TokenCodec([Fernet.generate_key().decode()])
STATE = {"cid": "spc_client", "ru": REDIRECT, "rue": True, "cc": "challenge", "st": "app-state",
         "sc": ["seo-pulse.read"], "aud": f"{PUBLIC}/mcp", "gv": "google-verifier"}


class Request:
    def __init__(self, **query):
        self.query_params = query


def id_token(**overrides):
    claims = {"iss": "https://accounts.google.com", "aud": "google-cid", "sub": "google-sub-1",
              "email": "Invited@Example.com", "email_verified": True, "exp": time.time() + 600}
    claims.update(overrides)
    return jwt.encode(claims, "unsigned-test-key-" * 2, "HS256")


def google_reply(status=200, scope="openid " + READ, refresh_token="google-rt", **claims):
    body = {"access_token": "google-at", "expires_in": 3599, "scope": scope, "id_token": id_token(**claims)}
    if refresh_token:
        body["refresh_token"] = refresh_token
    return httpx.Response(status, json=body)


@pytest.fixture
def sign_in(monkeypatch):
    signed, sent = [], []
    monkeypatch.setattr(auth.events, "emit", lambda event, severity="INFO", **fields:
                        signed.append((event, severity, fields)))

    def run(request, reply=None):
        def handler(google_request):
            sent.append((str(google_request.url), parse_qs(google_request.content.decode())))
            return reply
        provider = StatelessOAuthProvider(
            public_url=PUBLIC + "/", google_client_id="google-cid", google_client_secret="google-secret",
            codec=CODEC, access_policy=AccessPolicy(emails=["invited@example.com"]), redirect_hosts=["chatgpt.com"],
            credentials=Mock(), state_store=None, http_transport=httpx.MockTransport(handler))
        response = asyncio.run(provider.google_callback(request))
        return response, signed, sent, provider.credentials.prime

    return run


def state():
    return CODEC.seal("state", STATE)


@pytest.mark.parametrize("query", [{}, {"state": "not-a-state", "code": "c"},
                                   {"state": CODEC.seal("code", STATE), "code": "c"}])
def test_unknown_or_expired_state_shows_a_page(sign_in, query):
    response, signed, sent, prime = sign_in(Request(**query))
    assert response.status_code == 400 and "登入連結已失效" in response.body.decode()
    assert response.headers["cache-control"] == "no-store"
    assert signed == [("sign_in", "WARNING", {"outcome": "expired_state"})]
    assert sent == [] and not prime.called


@pytest.mark.parametrize("query", [{"error": "access_denied", "code": "c"}, {}])
def test_cancelled_sign_in_returns_to_the_app_with_an_error(sign_in, query):
    response, signed, sent, prime = sign_in(Request(state=state(), **query))
    assert response.status_code == 302
    location = urlparse(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT
    assert parse_qs(location.query) == {"error": ["access_denied"], "error_description": ["Google 授權未完成"],
                                        "state": ["app-state"]}
    assert signed == [("sign_in", "INFO", {"outcome": "cancelled"})]
    assert sent == [] and not prime.called


@pytest.mark.parametrize("reply", [google_reply(status=400), google_reply(aud="someone-else"),
                                   google_reply(iss="https://evil.example"), google_reply(email_verified=False),
                                   google_reply(sub="")])
def test_google_exchange_or_identity_failure_shows_a_page(sign_in, reply):
    response, signed, sent, prime = sign_in(Request(state=state(), code="google-code"), reply)
    assert response.status_code == 502 and "Google 登入失敗" in response.body.decode()
    assert signed == [("sign_in", "ERROR", {"outcome": "google_failed"})]
    assert sent == [("https://oauth2.googleapis.com/token", {
        "code": ["google-code"], "client_id": ["google-cid"], "client_secret": ["google-secret"],
        "redirect_uri": [PUBLIC + "/oauth/google/callback"], "grant_type": ["authorization_code"],
        "code_verifier": ["google-verifier"]})]
    assert not prime.called


def test_uninvited_account_shows_its_email(sign_in):
    response, signed, _, prime = sign_in(Request(state=state(), code="c"), google_reply(email="Other@Example.com"))
    assert response.status_code == 403 and "other@example.com 不在試點名單" in response.body.decode()
    assert signed == [("sign_in", "WARNING", {"outcome": "not_invited",
                                              "subject": auth.events.subject_hash("google-sub-1")})]
    assert not prime.called


@pytest.mark.parametrize("scope", ["openid", "openid https://www.googleapis.com/auth/webmasters.readonly", ""])
def test_missing_read_scope_shows_a_page(sign_in, scope):
    response, signed, _, prime = sign_in(Request(state=state(), code="c"), google_reply(scope=scope))
    assert response.status_code == 400 and "缺少必要權限" in response.body.decode()
    assert signed == [("sign_in", "WARNING", {"outcome": "missing_scope",
                                              "subject": auth.events.subject_hash("google-sub-1")})]
    assert not prime.called


def test_uninvited_is_reported_before_missing_scope(sign_in):
    response, signed, _, _ = sign_in(Request(state=state(), code="c"),
                                     google_reply(email="other@example.com", scope="openid"))
    assert response.status_code == 403 and signed[0][2]["outcome"] == "not_invited"


def test_missing_refresh_token_shows_a_page(sign_in):
    response, signed, _, prime = sign_in(Request(state=state(), code="c"), google_reply(refresh_token=None))
    assert response.status_code == 502 and "Google 未回傳授權" in response.body.decode()
    assert signed == [("sign_in", "ERROR", {"outcome": "no_refresh_token",
                                            "subject": auth.events.subject_hash("google-sub-1")})]
    assert not prime.called


def test_successful_sign_in_returns_a_sealed_code(sign_in):
    response, signed, _, prime = sign_in(Request(state=state(), code="c"), google_reply())
    assert response.status_code == 302
    location = urlparse(response.headers["location"])
    params = parse_qs(location.query)
    assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT and params["state"] == ["app-state"]
    code = CODEC.unseal("code", params["code"][0], auth.CODE_TTL)
    assert {key: value for key, value in code.items() if key != "iat"} == {
        "k": "code", "cid": "spc_client", "ru": REDIRECT, "rue": True, "cc": "challenge", "sc": ["seo-pulse.read"],
        "aud": f"{PUBLIC}/mcp", "sub": "google-sub-1", "em": "invited@example.com", "grt": "google-rt"}
    prime.assert_called_once_with("google-rt", "google-at", 3599)
    assert signed == [("sign_in", "INFO", {"outcome": "signed_in",
                                           "subject": auth.events.subject_hash("google-sub-1")})]
