# syntax=docker/dockerfile:1

FROM ghcr.io/astral-sh/uv:python3.14-alpine AS builder

# threnody comes from its git repository
RUN apk add --no-cache git

WORKDIR /src
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app

# The dependencies in a layer of their own: they change less often than the code
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable


FROM python:3.14-alpine

# tzdata for TZ, which decides when it is four o'clock and the library is read
RUN apk add --no-cache ffmpeg tzdata \
    && adduser -D -u 1000 cortege \
    && install -d -o cortege -g cortege /data /cache

COPY --from=builder /app /app
ENV PATH=/app/bin:$PATH PYTHONUNBUFFERED=1 \
    CORTEGE_LIBRARY=/music CORTEGE_DATA=/data CORTEGE_CACHE=/cache CORTEGE_HOST=0.0.0.0

USER cortege
VOLUME ["/data", "/cache"]
EXPOSE 8480

HEALTHCHECK --interval=1m --timeout=10s --start-period=30s \
    CMD wget -q -O /dev/null "http://127.0.0.1:${CORTEGE_PORT:-8480}/api/me"

ENTRYPOINT ["cortege"]
CMD ["serve"]
