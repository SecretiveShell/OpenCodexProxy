from fastapi import FastAPI

app = FastAPI(
    title="OpenCodexProxy",
    summary="OpenCodexProxy API",
    description="A proxy server for openai API via codex auth",
    version="1.0.0",
)

@app.get("/health")
def health_check():
    return {"status": "healthy"}