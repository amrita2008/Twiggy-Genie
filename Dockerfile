# syntax=docker/dockerfile:1.7

# Dependency build stage: install from the committed uv lockfile.
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.12.13 /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-default-groups --no-install-project

# Runtime stage: minimal image, non-root user, no build tools.
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=10000 \
    PATH="/app/.venv/bin:${PATH}"

RUN groupadd --system --gid 10001 twiggy \
    && useradd --system --uid 10001 --gid twiggy --no-create-home --shell /usr/sbin/nologin twiggy

WORKDIR /app

COPY --from=builder /app/.venv /app/.venv
COPY alembic.ini ./
COPY app ./app
COPY scripts ./scripts
# Seed data for a fresh database (run python -m scripts.seed).
COPY data/restaurants.json data/dishes.json ./data/

USER 10001:10001

EXPOSE 10000

# One process: run migrations once, then serve. "exec" makes uvicorn PID 1 so
# SIGTERM reaches it and shutdown is graceful. --workers 1 avoids competing
# migration processes and keeps in-memory SSE/rate-limit state consistent.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --proxy-headers --timeout-graceful-shutdown 30 --no-access-log"]
