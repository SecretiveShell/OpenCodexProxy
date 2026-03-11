from fastapi import FastAPI

from opencodexproxy.models import router as models_router
from opencodexproxy.oauth import build_authorization_url
from opencodexproxy.oauth import router as oauth_router
from opencodexproxy.proxy import router as proxy_router
from opencodexproxy.responses import router as responses_router

app = FastAPI(
    title="OpenCodexProxy",
    summary="OpenCodexProxy API",
    description="A proxy server for openai API via codex auth",
    version="1.0.0",
)

app.include_router(models_router, prefix="/v1")
app.include_router(responses_router, prefix="/v1")
app.include_router(proxy_router, prefix="/v1")
app.include_router(oauth_router, prefix="/oauth")
app.include_router(oauth_router, prefix="/auth")


@app.on_event("startup")
async def print_startup_auth_url() -> None:
    try:
        auth_url = build_authorization_url()
    except Exception as exc:  # noqa: BLE001
        print(f"[OpenCodexProxy] OAuth URL unavailable at startup: {exc}")
        return

    print("[OpenCodexProxy] OAuth authorization URL:")
    print(auth_url)
    print("[OpenCodexProxy] Browser page: http://localhost:1455/oauth/login")


@app.get("/health")
def health_check():
    return {"status": "healthy"}
