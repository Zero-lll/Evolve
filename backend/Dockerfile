ARG PYTHON_IMAGE=python:3.13-slim-bookworm
FROM ${PYTHON_IMAGE} AS builder

WORKDIR /build

RUN pip install --no-cache-dir --upgrade pip

COPY requirements.txt requirements-evolve.txt ./
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt -r requirements-evolve.txt

# ── runtime ──────────────────────────────────────────────────────────────────
FROM ${PYTHON_IMAGE}

WORKDIR /app

COPY --from=builder /install /usr/local

COPY . .

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    WEB_CONCURRENCY=1 EVOLVE_MODELS=/models

USER 10001:10001

EXPOSE 8000

CMD ["sh", "scripts/start_server.sh"]
