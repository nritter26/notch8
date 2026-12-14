# Build Goose migration tool
FROM golang:1.26-alpine AS goose-builder

ARG GOOSE_VERSION=v3.24.1

RUN go install github.com/pressly/goose/v3/cmd/goose@${GOOSE_VERSION}


# Python dependency builder
FROM ghcr.io/astral-sh/uv:latest AS uv

FROM python:3.14-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy

WORKDIR /app

# Install CA certificates for HTTPS connections
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Copy uv
COPY --from=uv /uv /uvx /bin/

# Install locked production dependencies
COPY pyproject.toml uv.lock ./

RUN uv sync --locked --no-dev --no-install-project

# Copy application
COPY api/ ./api/
COPY worker/ ./worker/
COPY migrations/ ./migrations/

# Copy Goose
COPY --from=goose-builder /go/bin/goose /usr/local/bin/goose

# Non-root application user
RUN groupadd --gid 10001 notch8 \
    && useradd --uid 10001 --gid notch8 --create-home notch8 \
    && chown -R notch8:notch8 /app /opt/venv

USER notch8

EXPOSE 8000

CMD ["/opt/venv/bin/uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
