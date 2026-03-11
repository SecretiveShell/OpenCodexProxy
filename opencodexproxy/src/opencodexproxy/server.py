from fastapi import FastAPI

from opencodexproxy.models import router as models_router
from opencodexproxy.oauth import router as oauth_router
from opencodexproxy.proxy import router as proxy_router

app = FastAPI(
    title="OpenCodexProxy",
    summary="OpenCodexProxy API",
    description="A proxy server for openai API via codex auth",
    version="1.0.0",
)

app.include_router(models_router, prefix="/v1")
app.include_router(proxy_router, prefix="/v1")
app.include_router(oauth_router, prefix="/oauth")
app.include_router(oauth_router, prefix="/auth")


@app.get("/health")
def health_check():
    return {"status": "healthy"}
