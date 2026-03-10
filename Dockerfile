FROM ghcr.io/astral-sh/uv:python3.12-bookworm-slim

WORKDIR /app/opencodexproxy

COPY opencodexproxy/ /app/opencodexproxy/

RUN uv sync --frozen --no-dev

ENV HOST=0.0.0.0
ENV PORT=8000
ENV PATH="/app/opencodexproxy/.venv/bin:${PATH}"

EXPOSE 8000

CMD ["opencodexproxy"]
