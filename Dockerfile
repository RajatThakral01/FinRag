# syntax=docker/dockerfile:1.7
# FinRAG: one image for the API (which also serves the web app) and the ingestion worker.
#   docker build -t finrag .
#   docker run finrag api | worker | migrate | seed AAPL MSFT

# ── 1. Web app ─────────────────────────────────────────────────────────────────
FROM node:22-alpine AS web
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# Operator details for the footer and legal pages (build args; see frontend/.env.example).
ARG VITE_OPERATOR_NAME=
ARG VITE_OPERATOR_URL=
ARG VITE_CONTACT_EMAIL=
ARG VITE_JURISDICTION=
ARG VITE_SITE_URL=
ARG VITE_BUILT_BY_NAME=
ARG VITE_BUILT_BY_URL=
ARG VITE_SOURCE_URL=
# No VITE_API_BASE_URL: the production build calls the API on its own origin.
RUN npm run build

# ── 2. Python dependencies (CPU-only torch) + baked models ─────────────────────
FROM python:3.12-slim AS python
COPY --from=ghcr.io/astral-sh/uv:0.10 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /build
COPY backend/pyproject.toml backend/uv.lock ./
# The lock resolves torch from PyPI (CUDA wheels on Linux, ~3 GB). Install the CPU build of
# the same version first, then everything else from the lock without the GPU packages.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv export --frozen --no-dev --extra sentry --no-hashes --no-emit-project -o req.txt \
 && TORCH="$(sed -n 's/^torch==\([^ ;]*\).*/\1/p' req.txt)" \
 && grep -Ev '^(torch|triton|nvidia-|cuda-)' req.txt > req-cpu.txt \
 && uv venv /opt/venv \
 && uv pip install --python /opt/venv/bin/python \
      --index-url https://download.pytorch.org/whl/cpu --extra-index-url https://pypi.org/simple \
      "torch==${TORCH}" \
 && uv pip install --python /opt/venv/bin/python -r req-cpu.txt

# Download the embedding model and the reranker at build time (no 500 MB fetch on first query).
ENV HF_HOME=/opt/models
ARG EMBEDDING_MODEL=sentence-transformers/all-mpnet-base-v2
ARG RERANKER_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2
RUN /opt/venv/bin/python -c "from sentence_transformers import SentenceTransformer, CrossEncoder; \
SentenceTransformer('${EMBEDDING_MODEL}'); CrossEncoder('${RERANKER_MODEL}')"

# ── 3. Runtime ────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime
RUN apt-get update \
 && apt-get install -y --no-install-recommends tini postgresql-client \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 finrag \
 && mkdir -p /data && chown finrag /data

COPY --from=python /opt/venv /opt/venv
COPY --from=python --chown=finrag /opt/models /opt/models
COPY --chown=finrag backend/app /app/backend/app
COPY --chown=finrag backend/alembic /app/backend/alembic
COPY --chown=finrag backend/alembic.ini /app/backend/alembic.ini
COPY --from=web --chown=finrag /web/dist /app/web
COPY --chown=finrag docker/entrypoint.sh /entrypoint.sh

ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/opt/models \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1 \
    ENVIRONMENT=production \
    DATA_DIR=/data \
    WEB_DIST=/app/web \
    PORT=8000

WORKDIR /app/backend
USER finrag
VOLUME ["/data"]
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=60s --retries=4 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health', timeout=4)" || exit 1

ENTRYPOINT ["/usr/bin/tini", "--", "/entrypoint.sh"]
CMD ["api"]
