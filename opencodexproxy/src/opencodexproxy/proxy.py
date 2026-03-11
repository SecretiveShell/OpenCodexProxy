import base64
import json
import os
from collections.abc import Mapping

import httpx
from fastapi import APIRouter, HTTPException, Request, Response
from starlette.background import BackgroundTask
from starlette.responses import StreamingResponse

from opencodexproxy.oauth import get_valid_access_token

HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}

PROXY_METHODS = ["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"]

router = APIRouter()


def _filtered_headers(headers: Mapping[str, str], *, include_host: bool) -> dict[str, str]:
    blocked = set(HOP_BY_HOP_HEADERS)
    if not include_host:
        blocked.add("host")
    blocked.add("content-length")
    return {k: v for k, v in headers.items() if k.lower() not in blocked}


def _upstream_base_url() -> str:
    upstream_base_url = os.getenv("OPENAI_BASE_URL", "https://chatgpt.com/backend-api/codex").strip()
    return upstream_base_url


def _base64url_decode(value: str) -> bytes:
    padded = value + "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(padded)


def _parse_chatgpt_account_id(access_token: str) -> str | None:
    try:
        parts = access_token.split(".")
        if len(parts) < 2:
            return None
        payload = json.loads(_base64url_decode(parts[1]))
        auth_block = payload.get("https://api.openai.com/auth")
        if not isinstance(auth_block, dict):
            return None
        account_id = auth_block.get("chatgpt_account_id")
        return str(account_id) if account_id else None
    except Exception:  # noqa: BLE001
        return None


async def _inject_auth_headers(headers: dict[str, str]) -> None:
    try:
        auth_token = await get_valid_access_token()
    except RuntimeError as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Failed to load OAuth token: {exc}") from exc

    if not auth_token:
        return

    if auth_token.lower().startswith("bearer "):
        access_token = auth_token[7:].strip()
        headers["authorization"] = auth_token
    else:
        access_token = auth_token.strip()
        headers["authorization"] = f"Bearer {access_token}"

    chatgpt_account_id = _parse_chatgpt_account_id(access_token)
    if chatgpt_account_id:
        headers["chatgpt-account-id"] = chatgpt_account_id

    headers.setdefault("originator", os.getenv("OPENAI_ORIGINATOR", "opencodexproxy"))


async def proxy_http_call(
    request: Request,
    upstream_base_url: str,
    *,
    upstream_path: str = "",
    timeout: float = 30.0,
) -> Response:
    base = upstream_base_url.rstrip("/")
    path = upstream_path.lstrip("/")
    upstream_url = f"{base}/{path}" if path else base

    raw_query = request.url.query.encode("utf-8")
    if raw_query:
        upstream_url = str(httpx.URL(upstream_url).copy_with(query=raw_query))

    body = await request.body()
    request_headers = _filtered_headers(request.headers, include_host=False)
    await _inject_auth_headers(request_headers)

    client = httpx.AsyncClient(timeout=timeout, follow_redirects=False)
    request_to_upstream = client.build_request(
        method=request.method,
        url=upstream_url,
        headers=request_headers,
        content=body,
    )

    try:
        upstream_response = await client.send(request_to_upstream, stream=True)
    except httpx.RequestError as exc:
        await client.aclose()
        raise HTTPException(status_code=502, detail=f"Upstream request failed: {exc}") from exc

    response_headers = _filtered_headers(upstream_response.headers, include_host=True)
    return StreamingResponse(
        upstream_response.aiter_raw(),
        status_code=upstream_response.status_code,
        headers=response_headers,
        background=BackgroundTask(_close_upstream_stream, upstream_response, client),
    )


async def _close_upstream_stream(
    upstream_response: httpx.Response,
    client: httpx.AsyncClient,
) -> None:
    await upstream_response.aclose()
    await client.aclose()


@router.api_route("/", methods=PROXY_METHODS)
async def proxy_v1_root(request: Request) -> Response:
    return await proxy_http_call(request, _upstream_base_url())


@router.api_route("/{path:path}", methods=PROXY_METHODS)
async def proxy_v1_path(path: str, request: Request) -> Response:
    return await proxy_http_call(request, _upstream_base_url(), upstream_path=path)
