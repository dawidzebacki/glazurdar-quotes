# Build from the repository root:
#   docker build -f services/api/Dockerfile --target runtime -t glazurdar-api .
#   docker buildx build --platform linux/arm64,linux/amd64 -f services/api/Dockerfile --target runtime .
# Secrets (rates.private.yaml, .env) are never copied in: see services/api/Dockerfile.dockerignore.
FROM python:3.12-slim-bookworm AS base
ENV PYTHONUNBUFFERED=1 PYTHONUTF8=1 UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH" \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
RUN pip install --no-cache-dir "uv>=0.5" \
    && apt-get update && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY services/core /app/services/core
COPY services/api /app/services/api
COPY rates.example.yaml /app/rates.example.yaml
COPY eval/synthetic /app/eval/synthetic
WORKDIR /app/services/api

FROM base AS test
RUN uv sync --frozen
RUN python -m playwright install --with-deps chromium
CMD ["python", "-m", "pytest", "-q"]

FROM base AS runtime
RUN uv sync --frozen --no-dev
# Chromium and the system libraries it needs (PDF). Works on linux/arm64 and linux/amd64.
RUN python -m playwright install --with-deps chromium \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --create-home --uid 10001 app \
    && mkdir -p /data && chown -R app:app /data /ms-playwright
USER app
ENV DATA_DIR=/data RATES_PATH=/run/rates/rates.private.yaml EVAL_DIR=/data/eval \
    PYTHONPATH=/app/services/api
EXPOSE 8100
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8100/health', timeout=4)"
CMD ["uvicorn", "glazurdar_api.app:factory", "--factory", "--host", "0.0.0.0", "--port", "8100"]
