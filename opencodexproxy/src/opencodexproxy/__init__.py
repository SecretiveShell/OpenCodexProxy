def main() -> None:
    import os
    import uvicorn

    from opencodexproxy.server import app

    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", 8000))

    uvicorn.run(app, host=host, port=port)
