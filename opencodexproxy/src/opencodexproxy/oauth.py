from __future__ import annotations

import base64
import hashlib
import os
import secrets
import time
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from starlette.responses import Response

from opencodexproxy.session_data import get_session_data_store

router = APIRouter()


class OAuthTokenPayload(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int | None = None
    refresh_token: str | None = None


class OAuthClient:
    def __init__(self) -> None:
        self._store = get_session_data_store()

    def create_authorization_url(
        self,
        *,
        redirect_uri: str,
        scope: str,
    ) -> str:
        state = _generate_urlsafe(32)
        code_verifier = _generate_urlsafe(64)
        code_challenge = _code_challenge(code_verifier)

        self._store.set_oauth_pkce_state(state=state, code_verifier=code_verifier)
        oauth_config = self._store.get_oauth_config()

        query = {
            "response_type": "code",
            "client_id": oauth_config.client_id,
            "redirect_uri": redirect_uri,
            "scope": scope,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "id_token_add_organizations": "true",
            "codex_cli_simplified_flow": "true",
            "originator": "opencodexproxy",
        }
        return f"{oauth_config.authorization_endpoint}?{urlencode(query)}"

    async def exchange_code_for_tokens(
        self,
        *,
        code: str,
        state: str,
        redirect_uri: str,
    ) -> OAuthTokenPayload:
        saved_state, code_verifier = self._store.get_oauth_pkce_state()
        if not saved_state or not code_verifier:
            raise HTTPException(status_code=400, detail="Missing PKCE state. Start OAuth login first.")
        if state != saved_state:
            raise HTTPException(status_code=400, detail="Invalid OAuth state")

        payload = {
            "grant_type": "authorization_code",
            "client_id": self._store.get_oauth_config().client_id,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": code_verifier,
        }

        token_data = await self._request_tokens(payload)
        self._store.set_oauth_tokens(
            access_token=token_data.access_token,
            token_type=token_data.token_type,
            refresh_token=token_data.refresh_token,
            expires_in=token_data.expires_in,
        )
        self._store.clear_oauth_pkce_state()
        return token_data

    async def get_valid_access_token(self) -> str | None:
        access_token = self._store.get_auth_token()
        if not access_token:
            return None

        refresh_window_seconds = self._store.get_oauth_config().refresh_window_seconds
        expires_at = self._store.get_access_token_expires_at()
        now = int(time.time())
        if expires_at <= 0 or now < (expires_at - refresh_window_seconds):
            return access_token

        refresh_token = self._store.get_refresh_token()
        if not refresh_token:
            return access_token

        token_data = await self._refresh_tokens(refresh_token)
        next_refresh_token = token_data.refresh_token or refresh_token
        self._store.set_oauth_tokens(
            access_token=token_data.access_token,
            token_type=token_data.token_type,
            refresh_token=next_refresh_token,
            expires_in=token_data.expires_in,
        )
        return token_data.access_token

    async def _refresh_tokens(self, refresh_token: str) -> OAuthTokenPayload:
        payload = {
            "grant_type": "refresh_token",
            "client_id": self._store.get_oauth_config().client_id,
            "refresh_token": refresh_token,
        }
        return await self._request_tokens(payload)

    async def _request_tokens(self, payload: dict[str, str]) -> OAuthTokenPayload:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(
                    self._store.get_oauth_config().token_endpoint,
                    data=payload,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
        except httpx.RequestError as exc:
            raise HTTPException(status_code=502, detail=f"OAuth token request failed: {exc}") from exc

        if response.status_code >= 400:
            raise HTTPException(status_code=400, detail=f"OAuth token exchange failed: {response.text}")

        try:
            return OAuthTokenPayload.model_validate(response.json())
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(status_code=500, detail="OAuth token response was invalid") from exc


def _generate_urlsafe(num_bytes: int) -> str:
    return secrets.token_urlsafe(num_bytes)


def _code_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("utf-8")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("utf-8")


def _default_scope() -> str:
    return get_session_data_store().get_oauth_config().scope


def _resolve_redirect_uri(redirect_uri: str | None) -> str:
    configured_redirect_uri = get_session_data_store().get_oauth_config().redirect_uri
    resolved = (redirect_uri or os.getenv("OAUTH_REDIRECT_URI", configured_redirect_uri)).strip()
    if not resolved:
        raise HTTPException(
            status_code=400,
            detail="redirect_uri is required (query param or OAUTH_REDIRECT_URI env var)",
        )
    return resolved


_oauth_client = OAuthClient()


def build_authorization_url(
    *,
    redirect_uri: str | None = None,
    scope: str | None = None,
) -> str:
    resolved_redirect_uri = _resolve_redirect_uri(redirect_uri)
    resolved_scope = scope or _default_scope()
    return _oauth_client.create_authorization_url(
        redirect_uri=resolved_redirect_uri,
        scope=resolved_scope,
    )


@router.get("/login")
def oauth_login(
    request: Request,
    redirect_uri: str | None = Query(default=None),
    scope: str | None = Query(default=None),
) -> Response:
    authorization_url = build_authorization_url(redirect_uri=redirect_uri, scope=scope)
    accept = (request.headers.get("accept") or "").lower()
    if "text/html" in accept:
        html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>OpenCodexProxy OAuth Login</title>
  <style>
    body {{ font-family: ui-sans-serif, system-ui, sans-serif; max-width: 760px; margin: 40px auto; padding: 0 16px; }}
    a.button {{ display: inline-block; padding: 10px 14px; background: #111827; color: #fff; text-decoration: none; border-radius: 8px; }}
    code {{ display: block; margin-top: 14px; padding: 10px; background: #f3f4f6; border-radius: 6px; word-break: break-all; }}
  </style>
</head>
<body>
  <h1>OpenCodexProxy OAuth</h1>
  <p>Click to authenticate with OpenAI:</p>
  <p><a class="button" href="{authorization_url}">Continue to OpenAI Login</a></p>
  <p>Direct URL:</p>
  <code>{authorization_url}</code>
</body>
</html>"""
        return HTMLResponse(content=html)
    return {"authorization_url": authorization_url}


@router.get("/callback")
async def oauth_callback(
    code: str,
    state: str,
    redirect_uri: str | None = Query(default=None),
) -> dict[str, str | int | None]:
    resolved_redirect_uri = _resolve_redirect_uri(redirect_uri)
    token_data = await _oauth_client.exchange_code_for_tokens(
        code=code,
        state=state,
        redirect_uri=resolved_redirect_uri,
    )
    expires_at = get_session_data_store().get_access_token_expires_at()
    return {
        "token_type": token_data.token_type,
        "expires_at": expires_at,
        "has_refresh_token": bool(get_session_data_store().get_refresh_token()),
    }


async def get_valid_access_token() -> str | None:
    return await _oauth_client.get_valid_access_token()
