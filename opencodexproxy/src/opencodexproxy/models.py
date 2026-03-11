from __future__ import annotations

from importlib.metadata import version as package_version
import os
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException, Request
from openai.types import Model

from opencodexproxy.proxy import _filtered_headers, _inject_auth_headers, _upstream_base_url

router = APIRouter()


def _client_version() -> str:
    configured = os.getenv("OPENAI_CLIENT_VERSION", "").strip()
    if configured:
        return configured

    try:
        full_version = package_version("opencodexproxy")
    except Exception:  # noqa: BLE001
        return "0.1.0"

    core = full_version.split("-", 1)[0]
    core = core.split("+", 1)[0]
    parts = core.split(".")
    if len(parts) >= 3:
        return ".".join(parts[:3])
    return core or "0.1.0"


def _normalise_models_payload(payload: Any) -> dict[str, Any]:
    model_ids: list[str] = []
    candidate_items: list[Any]

    if isinstance(payload, dict):
        if isinstance(payload.get("data"), list):
            candidate_items = payload["data"]
        elif isinstance(payload.get("models"), list):
            candidate_items = payload["models"]
        else:
            candidate_items = [payload]
    elif isinstance(payload, list):
        candidate_items = payload
    else:
        candidate_items = []

    for item in candidate_items:
        if isinstance(item, str) and item.strip():
            model_ids.append(item.strip())
            continue
        if not isinstance(item, dict):
            continue
        raw_id = item.get("id") or item.get("model") or item.get("slug") or item.get("name")
        if isinstance(raw_id, str) and raw_id.strip():
            model_ids.append(raw_id.strip())

    unique_ids = list(dict.fromkeys(model_ids))
    models = [
        Model(
            id=model_id,
            created=0,
            object="model",
            owned_by="openai",
        )
        for model_id in unique_ids
    ]
    return {
        "object": "list",
        "data": [model.model_dump(mode="json") for model in models],
    }


@router.get("/models")
async def list_models(request: Request) -> dict[str, Any]:
    upstream_query_params = dict(request.query_params)
    upstream_query_params.setdefault("client_version", _client_version())
    upstream_url = str(
        httpx.URL(_upstream_base_url().rstrip("/") + "/models").copy_set_param(
            "client_version", upstream_query_params.pop("client_version")
        )
    )
    for key, value in upstream_query_params.items():
        upstream_url = str(httpx.URL(upstream_url).copy_set_param(key, value))

    request_headers = _filtered_headers(request.headers, include_host=False)
    await _inject_auth_headers(request_headers)

    try:
        async with httpx.AsyncClient(timeout=30.0, follow_redirects=False) as client:
            upstream_response = await client.get(upstream_url, headers=request_headers)
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail=f"Upstream models request failed: {exc}") from exc

    if upstream_response.status_code >= 400:
        raise HTTPException(status_code=upstream_response.status_code, detail=upstream_response.text)

    try:
        payload = upstream_response.json()
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="Upstream models response was not valid JSON") from exc

    return _normalise_models_payload(payload)
