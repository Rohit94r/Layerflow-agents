# LayerFlow API + worker image (same image, different command). Build context: repository root.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CONTENT_ROOT=/srv/layerflow \
    ARTIFACTS_DIR=/data/artifacts \
    FETCH_CACHE_DIR=/data/cache \
    BACKUP_DIR=/data/backups

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates tini \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 layerflow

WORKDIR /app
COPY apps/api/pyproject.toml ./
RUN mkdir -p app && touch app/__init__.py && pip install . && rm -rf app build *.egg-info

COPY apps/api/ ./
RUN pip install --no-deps . && chmod +x /app/docker-entrypoint.sh

# Platform config read at runtime (agent catalogue).
COPY config/ /srv/layerflow/config/
COPY scripts/ /srv/layerflow/scripts/

RUN mkdir -p /data/artifacts /data/cache /data/backups \
    && chown -R layerflow:layerflow /data
USER layerflow

EXPOSE 8000
ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker-entrypoint.sh"]
CMD ["api"]
