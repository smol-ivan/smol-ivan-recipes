# syntax=docker/dockerfile:1

# --- Builder: resolve and install dependencies into /app/.venv with uv ---
FROM python:3.13-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first, so this layer is cached until the lockfile changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --locked --no-dev --no-install-project

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev

# --- Runtime: only the virtualenv and the application code ---
FROM python:3.13-slim AS runtime

RUN groupadd --system app && useradd --system --gid app --no-create-home app

WORKDIR /app
COPY --from=builder --chown=app:app /app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

USER app
EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# --- Lambda: the same image plus AWS Lambda Web Adapter ---
# The adapter is a Lambda extension that turns invocations into HTTP requests to the server
# the CMD starts, so uvicorn runs unchanged and the image still works with `docker run`.
# Build it with --target lambda. `runtime` stays the local image used by docker compose.
FROM runtime AS lambda

COPY --from=public.ecr.aws/awsguru/aws-lambda-adapter:1.0.0 /lambda-adapter /opt/extensions/lambda-adapter

# The port uvicorn listens on, and a TCP readiness check: /health queries the database and
# must not hold up the cold start while Neon wakes up. Events that are not HTTP requests (the
# daily EventBridge Scheduler task, D99) arrive as a POST to the pass-through path, which API
# Gateway does not route.
ENV AWS_LWA_PORT=8000 \
    AWS_LWA_READINESS_CHECK_PROTOCOL=tcp \
    AWS_LWA_PASS_THROUGH_PATH=/internal/events
