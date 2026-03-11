from __future__ import annotations

import json
import os
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.background import BackgroundTask
from starlette.responses import Response
from starlette.responses import StreamingResponse

from opencodexproxy.proxy import _filtered_headers, _inject_auth_headers, _upstream_base_url

router = APIRouter()


def _default_instructions() -> str:
    return os.getenv("OPENAI_DEFAULT_INSTRUCTIONS", "You are a helpful assistant.")


def _normalise_responses_payload(payload: Any) -> tuple[dict[str, Any], bool]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="Request body must be a JSON object")

    request_streaming = bool(payload.get("stream"))
    normalised = dict(payload)

    if not normalised.get("instructions"):
        normalised["instructions"] = _default_instructions()

    input_value = normalised.get("input")
    if isinstance(input_value, str):
        normalised["input"] = [
            {
                "role": "user",
                "content": [{"type": "input_text", "text": input_value}],
            }
        ]
    elif isinstance(input_value, dict):
        normalised["input"] = [input_value]

    # Codex backend requirements.
    normalised["store"] = False
    normalised["stream"] = True
    return normalised, request_streaming


def _iter_sse_json_chunks(chunk: str, buffer: str) -> tuple[list[dict[str, Any]], str]:
    events: list[dict[str, Any]] = []
    buffer += chunk
    while "\n\n" in buffer:
        block, buffer = buffer.split("\n\n", 1)
        data_lines = []
        for line in block.splitlines():
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if not data_lines:
            continue
        data = "\n".join(data_lines)
        if data == "[DONE]":
            break
        try:
            parsed = json.loads(data)
        except json.JSONDecodeError:
            continue
        if isinstance(parsed, dict):
            events.append(parsed)
    return events, buffer


async def _collect_completed_response(upstream_response: httpx.Response) -> dict[str, Any]:
    completed_response: dict[str, Any] | None = None
    buffer = ""
    async for chunk in upstream_response.aiter_text():
        events, buffer = _iter_sse_json_chunks(chunk, buffer)
        for event in events:
            if event.get("type") == "response.failed":
                raise HTTPException(status_code=502, detail=f"Upstream response failed: {event}")
            if event.get("type") == "response.completed" and isinstance(event.get("response"), dict):
                completed_response = event["response"]
    if completed_response is None:
        raise HTTPException(
            status_code=502,
            detail="Upstream did not return a completed response event",
        )
    return completed_response


@router.post("/responses")
async def create_response(request: Request) -> Response:
    try:
        payload = await request.json()
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Request body must be valid JSON") from exc

    upstream_payload, request_streaming = _normalise_responses_payload(payload)
    request_headers = _filtered_headers(request.headers, include_host=False)
    await _inject_auth_headers(request_headers)
    request_headers["content-type"] = "application/json"

    upstream_url = str(httpx.URL(_upstream_base_url().rstrip("/") + "/responses"))

    client = httpx.AsyncClient(timeout=60.0, follow_redirects=False)
    request_to_upstream = client.build_request(
        method="POST",
        url=upstream_url,
        headers=request_headers,
        json=upstream_payload,
    )

    try:
        upstream_response = await client.send(request_to_upstream, stream=True)
    except httpx.RequestError as exc:
        await client.aclose()
        raise HTTPException(status_code=502, detail=f"Upstream responses request failed: {exc}") from exc

    if upstream_response.status_code >= 400:
        body_text = await upstream_response.aread()
        await upstream_response.aclose()
        await client.aclose()
        raise HTTPException(status_code=upstream_response.status_code, detail=body_text.decode("utf-8", errors="replace"))

    if request_streaming:
        response_headers = _filtered_headers(upstream_response.headers, include_host=True)
        return StreamingResponse(
            upstream_response.aiter_raw(),
            status_code=upstream_response.status_code,
            headers=response_headers,
            background=BackgroundTask(_close_stream, upstream_response, client),
        )

    try:
        completed_response = await _collect_completed_response(upstream_response)
    finally:
        await upstream_response.aclose()
        await client.aclose()
    return JSONResponse(content=completed_response)


async def _close_stream(upstream_response: httpx.Response, client: httpx.AsyncClient) -> None:
    await upstream_response.aclose()
    await client.aclose()
