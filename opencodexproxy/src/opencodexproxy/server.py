from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI

from opencodexproxy.models import router as models_router
from opencodexproxy.oauth import build_authorization_url
from opencodexproxy.oauth import router as oauth_router
from opencodexproxy.proxy import router as proxy_router
from opencodexproxy.responses import router as responses_router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logger = logging.getLogger("uvicorn.error")
    try:
        auth_url = build_authorization_url()
    except Exception as exc:  # noqa: BLE001
        logger.info("[OpenCodexProxy] OAuth URL unavailable at startup: %s", exc)
    else:
        logger.info("[OpenCodexProxy] OAuth authorization URL:")
        logger.info("%s", auth_url)
        logger.info("[OpenCodexProxy] Browser page: http://localhost:1455/oauth/login")
    yield


app = FastAPI(
    title="OpenCodexProxy",
    summary="OpenCodexProxy API",
    description="A proxy server for openai API via codex auth",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(models_router, prefix="/v1")
app.include_router(responses_router, prefix="/v1")
app.include_router(proxy_router, prefix="/v1")
app.include_router(oauth_router, prefix="/oauth")
app.include_router(oauth_router, prefix="/auth")


@app.get("/health")
def health_check():
    return {"status": "healthy"}
