from fastapi import FastAPI

from opencodexproxy.proxy import router as proxy_router

app = FastAPI(
    title="OpenCodexProxy",
    summary="OpenCodexProxy API",
    description="A proxy server for openai API via codex auth",
    version="1.0.0",
)

app.include_router(proxy_router, prefix="/v1")


@app.get("/health")
def health_check():
    return {"status": "healthy"}
