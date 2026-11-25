# Build context: repository root (the uv workspace needs sdk/ and core/)
FROM python:3.12-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY sdk ./sdk
COPY core ./core
COPY edge/pyproject.toml ./edge/pyproject.toml
RUN uv sync --frozen --no-dev --package fitlab-core

FROM python:3.12-slim
RUN useradd --create-home --uid 10001 fitlab && mkdir -p /data/media && chown -R fitlab /data
COPY --from=build /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 MODULES_DIR=/modules STORAGE_DIR=/data/media
WORKDIR /app/core
USER fitlab
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn --factory app.main:app_factory --host 0.0.0.0 --port 8000"]
