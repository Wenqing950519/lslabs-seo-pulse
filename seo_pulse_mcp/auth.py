"""Hosted-mode OAuth: SEO Pulse is its own authorization server, Google is the identity provider.

ChatGPT (or any MCP client) registers with us, signs the user in through Google, and gets
SEO Pulse tokens. Google grants stay inside encrypted tokens:

- client registrations are HMAC-signed into the client_id itself (redirect URIs included);
- authorization codes, access tokens and refresh tokens are Fernet-encrypted blobs
  (AES-128-CBC + HMAC-SHA256) that carry the caller's Google refresh token;
- the AI client holds those blobs, and the server decrypts them in memory per request.

Firestore stores only HMAC code claims and call counters, with TTL cleanup; it does
not store anyone's Google grant. Issued refresh tokens cannot be
revoked one by one (Google grant revocation takes effect after propagation and
existing cached results may remain readable). Authorization code claims are atomic
across processes and revisions; see docs/hosting.md.
"""
import base64
import hashlib
import hmac
import html
import json
import secrets
import time
from urllib.parse import urlencode, urlparse

import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from mcp.server.auth.provider import (AccessToken, AuthorizationCode, AuthorizationParams, AuthorizeError,
                                      RefreshToken, RegistrationError, TokenError, construct_redirect_uri)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import Field
from starlette.responses import HTMLResponse, RedirectResponse

from . import events
from .admission import AdmissionUnavailable, state_call
from .branding import WEBSITE_URL
from .connectors.credentials import GA4_SCOPES, GSC_SCOPES

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GOOGLE_ISSUERS = ("https://accounts.google.com", "accounts.google.com")
GOOGLE_SCOPES = ("openid", "email", *GSC_SCOPES, *GA4_SCOPES)
READ_SCOPES = (*GSC_SCOPES, *GA4_SCOPES)
SCOPE = "seo-pulse.read"
CALLBACK_PATH = "/oauth/google/callback"
GEMINI_REDIRECT_HOST = "vertexaisearch.cloud.google.com"
GEMINI_REDIRECT_URI = f"https://{GEMINI_REDIRECT_HOST}/oauth-redirect"
CONTACT = "me@lslabs.tw"

STATE_TTL = 600
CODE_TTL = 120
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400


class GoogleAccessToken(AccessToken):
    google_refresh_token: str = Field(repr=False)
    email: str | None = Field(default=None, repr=False)


class GoogleAuthorizationCode(AuthorizationCode):
    google_refresh_token: str = Field(repr=False)
    email: str | None = Field(default=None, repr=False)


class GoogleRefreshToken(RefreshToken):
    google_refresh_token: str = Field(repr=False)
    email: str | None = Field(default=None, repr=False)


def _b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class TokenCodec:
    """Seals payloads with the first key; opens with any key, so keys can be rotated."""

    def __init__(self, keys):
        if not keys:
            raise ValueError("請設定 SEO_PULSE_TOKEN_KEYS（可用 seo-pulse keygen 產生）。")
        fernets = [Fernet(key) for key in keys]
        self._fernet = MultiFernet(fernets)
        self._mac_keys = [hashlib.sha256(b"seo-pulse-client|" + _unb64(key)).digest() for key in keys]

    def seal(self, kind, payload, now=None):
        data = json.dumps({"k": kind, "iat": int(now or time.time()), **payload}, separators=(",", ":"))
        if now is None:
            return self._fernet.encrypt(data.encode()).decode()
        return self._fernet.encrypt_at_time(data.encode(), int(now)).decode()

    def unseal(self, kind, token, ttl):
        try:
            encoded = token.encode("ascii")
            # Fernet's permissive decoder accepts multiple strings for one blob.
            # Code replay claims hash the issued string, so require its unique
            # padded URL-safe representation before decrypting or claiming it.
            raw = base64.b64decode(encoded, altchars=b"-_", validate=True)
            if base64.urlsafe_b64encode(raw) != encoded:
                return None
            data = json.loads(self._fernet.decrypt(encoded, ttl=ttl))
        except (InvalidToken, ValueError, TypeError, AttributeError):
            return None
        return data if isinstance(data, dict) and data.get("k") == kind else None

    def sign(self, message, key_index=0):
        return _b64(hmac.new(self._mac_keys[key_index], message, hashlib.sha256).digest())

    def verify(self, message, signature):
        """Index of the key that made `signature`, or None."""
        # client_id comes from an unauthenticated query parameter. compare_digest
        # on str rejects non-ASCII rather than returning False.
        if not isinstance(signature, str) or len(signature) != 43 or not signature.isascii():
            return None
        for index in range(len(self._mac_keys)):
            if hmac.compare_digest(self.sign(message, index), signature):
                return index
        return None


class AccessPolicy:
    """Pilot invite list: exact emails and/or whole email domains; open only when configured so."""

    def __init__(self, emails=(), domains=(), open_signup=False):
        self.emails = {e.strip().lower() for e in emails if e.strip()}
        self.domains = {d.strip().lower().lstrip("@") for d in domains if d.strip()}
        self.open_signup = open_signup

    def allows(self, email):
        if self.open_signup:
            return True
        email = (email or "").lower()
        return email in self.emails or email.rpartition("@")[2] in self.domains


def _page(status, title, body):
    """Plain page shown in the sign-in window when the flow cannot return to the AI app."""
    contact = f'<a href="mailto:{CONTACT}">{CONTACT}</a>'
    link = f'<a href="{WEBSITE_URL}?utm_source=seo-pulse&amp;utm_medium=oauth&amp;utm_campaign=sign-in">SEO Pulse 說明</a>'
    content = (f'<!doctype html><html lang="zh-Hant-TW"><head><meta charset="utf-8">'
               f'<meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}｜SEO Pulse</title>'
               f'<link rel="icon" href="https://lslabs.tw/brand/logos/ls-labs/favicon.svg?v=20261023" type="image/svg+xml">'
               f'<style>body{{font-family:system-ui,"Noto Sans TC",sans-serif;max-width:34rem;margin:12vh auto;'
               f'padding:0 24px;line-height:1.7;color:#F8FAFC;background:#070B14}}a{{color:#60A5FA}}'
               f'a:focus-visible{{outline:2px solid #60A5FA;outline-offset:5px}}header{{display:flex;align-items:center;gap:20px;'
               f'padding-bottom:24px;border-bottom:1px solid #334155;margin-bottom:40px}}header img{{width:150px;height:auto}}'
               f'header span{{color:#94A3B8}}h1{{font-size:1.8rem}}</style></head>'
               f'<body><header><a href="https://lslabs.tw/"><img src="https://lslabs.tw/brand/logos/ls-labs/ls-labs-logo-white.svg" alt="LS-Labs" width="150" height="40"></a><span>SEO Pulse</span></header>'
               f'<main><h1>{html.escape(title)}</h1><p>{html.escape(body)}</p>'
               f'<p>問題請寄 {contact}。{link}</p>'
               '<p><a href="/demo" referrerpolicy="no-referrer">免登入試看網站健檢</a></p></main></body></html>')
    return HTMLResponse(content, status_code=status, headers={"Cache-Control": "no-store"})


def _signed(outcome, severity="INFO", subject=None):
    """Sign-in funnel event; the email never leaves this module, only a hash of `sub`."""
    fields = {"subject": events.subject_hash(subject)} if subject else {}
    events.emit("sign_in", severity, outcome=outcome, **fields)


class StatelessOAuthProvider:
    """OAuthAuthorizationServerProvider for the MCP SDK; see the module docstring."""

    def __init__(self, *, public_url, google_client_id, google_client_secret, codec, access_policy,
                 redirect_hosts, credentials, state_store, http_transport=None):
        self.public_url = public_url.rstrip("/")
        self.resource_url = f"{self.public_url}/mcp"
        self.google_client_id, self.google_client_secret = google_client_id, google_client_secret
        self.codec, self.access_policy = codec, access_policy
        self.redirect_hosts = {h.lower() for h in redirect_hosts}
        self.credentials = credentials
        self._http_transport = http_transport
        self._state_store = state_store

    # --- client registration (RFC 7591), stateless --------------------------------

    def _redirect_allowed(self, uri):
        parsed = urlparse(str(uri))
        host = (parsed.hostname or "").lower()
        if host == GEMINI_REDIRECT_HOST or host.endswith("." + GEMINI_REDIRECT_HOST):
            return GEMINI_REDIRECT_HOST in self.redirect_hosts and str(uri) == GEMINI_REDIRECT_URI
        if parsed.scheme == "http":
            return host in ("127.0.0.1", "localhost", "::1")
        return parsed.scheme == "https" and (host in self.redirect_hosts
                                             or any(host.endswith("." + h) for h in self.redirect_hosts))

    def _client_secret(self, client_id, key_index):
        return self.codec.sign(b"secret|" + client_id.encode(), key_index)

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        uris = [str(u) for u in client_info.redirect_uris or []]
        if not uris or not all(self._redirect_allowed(u) for u in uris):
            raise RegistrationError("invalid_redirect_uri",
                                    "redirect_uri 不在允許清單（ChatGPT、Claude 或本機 loopback）。")
        method = client_info.token_endpoint_auth_method or "client_secret_post"
        body = _b64(json.dumps({"u": uris, "m": method, "n": (client_info.client_name or "")[:60]},
                               separators=(",", ":"), ensure_ascii=False).encode())
        client_id = f"spc_{body}.{self.codec.sign(body.encode())}"
        # The SDK returns this same object to the client, so the stateless id and secret replace its random ones.
        client_info.client_id = client_id
        client_info.client_secret = None if method == "none" else self._client_secret(client_id, 0)
        client_info.client_secret_expires_at = None

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        if not client_id.startswith("spc_") or "." not in client_id:
            return None
        body, _, signature = client_id[4:].rpartition(".")
        key_index = self.codec.verify(body.encode(), signature)
        if key_index is None:
            return None
        try:
            data = json.loads(_unb64(body))
        except ValueError:
            return None
        method = data.get("m", "client_secret_post")
        return OAuthClientInformationFull(
            client_id=client_id, redirect_uris=data["u"], token_endpoint_auth_method=method,
            client_secret=None if method == "none" else self._client_secret(client_id, key_index),
            grant_types=["authorization_code", "refresh_token"], response_types=["code"],
            client_name=data.get("n") or None, scope=SCOPE)

    # --- authorization: hand off to Google, come back with our own code -----------

    def _resource(self, requested):
        if requested and requested.rstrip("/") != self.resource_url:
            raise AuthorizeError("invalid_request", f"resource 必須是 {self.resource_url}")
        return self.resource_url

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        verifier = secrets.token_urlsafe(48)
        state = self.codec.seal("state", {
            "cid": client.client_id, "ru": str(params.redirect_uri), "rue": params.redirect_uri_provided_explicitly,
            "cc": params.code_challenge, "st": params.state, "sc": params.scopes or [SCOPE],
            "aud": self._resource(params.resource), "gv": verifier})
        challenge = _b64(hashlib.sha256(verifier.encode()).digest())
        return GOOGLE_AUTH_URL + "?" + urlencode({
            "client_id": self.google_client_id, "redirect_uri": self.public_url + CALLBACK_PATH,
            "response_type": "code", "scope": " ".join(GOOGLE_SCOPES), "access_type": "offline",
            "prompt": "consent", "state": state, "code_challenge": challenge, "code_challenge_method": "S256"})

    async def _google_tokens(self, code, verifier):
        async with httpx.AsyncClient(timeout=15, transport=self._http_transport) as client:
            response = await client.post(GOOGLE_TOKEN_URL, data={
                "code": code, "client_id": self.google_client_id, "client_secret": self.google_client_secret,
                "redirect_uri": self.public_url + CALLBACK_PATH, "grant_type": "authorization_code",
                "code_verifier": verifier})
        if response.status_code != 200:
            return None
        return response.json()

    def _identity(self, tokens):
        """Claims of the ID token Google returned on this TLS exchange (OIDC Core 3.1.3.7)."""
        try:
            claims = jwt.decode(tokens.get("id_token", ""), options={"verify_signature": False})
        except jwt.PyJWTError:
            return None
        if claims.get("iss") not in GOOGLE_ISSUERS or claims.get("aud") != self.google_client_id:
            return None
        if not claims.get("sub") or not claims.get("email_verified"):
            return None
        return claims

    def _access_refusal(self, tokens, email, subject):
        """The page for an account outside the invite list or without both read scopes, else None."""
        if not self.access_policy.allows(email):
            _signed("not_invited", "WARNING", subject)
            return _page(403, "尚未開放這個帳號",
                         f"SEO Pulse 雲端版目前採邀請制，{email} 不在試點名單。申請試用請寫信並附上要授權的 Google 帳號。")
        if not set(READ_SCOPES) <= set(tokens.get("scope", "").split()):
            _signed("missing_scope", "WARNING", subject)
            return _page(400, "缺少必要權限",
                         "請在 Google 授權畫面同時勾選 Search Console 與 Google Analytics 的唯讀權限，再回到 AI App 重新連線。")
        return None

    async def google_callback(self, request):
        query = request.query_params
        state = self.codec.unseal("state", query.get("state", ""), STATE_TTL)
        if state is None:
            _signed("expired_state", "WARNING")
            return _page(400, "登入連結已失效", "這個登入連結已過期或無效，請回到 AI App 重新連線 SEO Pulse。")
        if query.get("error") or not query.get("code"):
            _signed("cancelled")
            return RedirectResponse(construct_redirect_uri(state["ru"], error="access_denied",
                                                           error_description="Google 授權未完成", state=state["st"]), 302)
        tokens = await self._google_tokens(query["code"], state["gv"])
        claims = self._identity(tokens) if tokens else None
        if claims is None:
            _signed("google_failed", "ERROR")
            return _page(502, "Google 登入失敗", "無法向 Google 完成登入，請稍後重試。")
        email = claims.get("email", "").lower()
        subject = claims["sub"]
        refusal = self._access_refusal(tokens, email, subject)
        if refusal is not None:
            return refusal
        refresh_token = tokens.get("refresh_token")
        if not refresh_token:
            _signed("no_refresh_token", "ERROR", subject)
            return _page(502, "Google 未回傳授權", "Google 沒有回傳長期授權，請到 Google 帳戶的第三方連線移除 SEO Pulse 後重試。")
        self.credentials.prime(refresh_token, tokens.get("access_token"), tokens.get("expires_in", 0))
        code = self.codec.seal("code", {
            "cid": state["cid"], "ru": state["ru"], "rue": state["rue"], "cc": state["cc"], "sc": state["sc"],
            "aud": state["aud"], "sub": claims["sub"], "em": email, "grt": refresh_token})
        _signed("signed_in", "INFO", subject)
        return RedirectResponse(construct_redirect_uri(state["ru"], code=code, state=state["st"]), 302)

    # --- token endpoint ------------------------------------------------------------

    async def load_authorization_code(self, client, authorization_code):
        data = self.codec.unseal("code", authorization_code, CODE_TTL)
        if data is None or data["cid"] != client.client_id:
            return None
        return GoogleAuthorizationCode(
            code=authorization_code, scopes=data["sc"], expires_at=data["iat"] + CODE_TTL, client_id=data["cid"],
            code_challenge=data["cc"], redirect_uri=data["ru"], redirect_uri_provided_explicitly=data["rue"],
            resource=data["aud"], subject=data["sub"], google_refresh_token=data["grt"], email=data.get("em"))

    def _issue(self, client_id, grant, scopes):
        """Access and refresh tokens for `grant` (an authorization code or a refresh token)."""
        claims = {"cid": client_id, "sub": grant.subject, "grt": grant.google_refresh_token, "sc": scopes,
                  "aud": grant.resource, "em": grant.email}
        return OAuthToken(access_token=self.codec.seal("at", claims), token_type="Bearer", expires_in=ACCESS_TTL,
                          scope=" ".join(scopes), refresh_token=self.codec.seal("rt", claims))

    async def exchange_authorization_code(self, client, authorization_code):
        try:
            claimed = await state_call(lambda: self._state_store.claim_code(
                authorization_code.code, authorization_code.expires_at))
        except AdmissionUnavailable:
            raise TokenError("invalid_grant", "使用量驗證服務暫時無法使用，請稍後重新登入。") from None
        if not claimed:
            raise TokenError("invalid_grant", "authorization code already used")
        return self._issue(client.client_id, authorization_code, authorization_code.scopes)

    async def load_refresh_token(self, client, refresh_token):
        data = self.codec.unseal("rt", refresh_token, REFRESH_TTL)
        if data is None or data["cid"] != client.client_id or not self.access_policy.allows(data.get("em")):
            return None
        return GoogleRefreshToken(token=refresh_token, client_id=data["cid"], scopes=data["sc"],
                                  expires_at=data["iat"] + REFRESH_TTL, resource=data["aud"], subject=data["sub"],
                                  google_refresh_token=data["grt"], email=data.get("em"))

    async def exchange_refresh_token(self, client, refresh_token, scopes):
        return self._issue(client.client_id, refresh_token, scopes)

    async def load_access_token(self, token):
        data = self.codec.unseal("at", token, ACCESS_TTL)
        # Re-checking the invite list on every request makes removal take effect at once.
        if data is None or not self.access_policy.allows(data.get("em")):
            return None
        return GoogleAccessToken(token=token, client_id=data["cid"], scopes=data["sc"],
                                 expires_at=data["iat"] + ACCESS_TTL, resource=data["aud"], subject=data["sub"],
                                 google_refresh_token=data["grt"], email=data.get("em"))

    async def revoke_token(self, token):
        """Request Google grant revocation; encrypted tokens and result caches expire separately."""
        refresh_token = getattr(token, "google_refresh_token", None)
        if not refresh_token:
            return
        self.credentials.forget(refresh_token)
        try:
            async with httpx.AsyncClient(timeout=10, transport=self._http_transport) as client:
                await client.post(GOOGLE_REVOKE_URL, data={"token": refresh_token})
        except httpx.HTTPError:
            pass
