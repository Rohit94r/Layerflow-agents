# Aentazo API + worker image (same image, different command). Build context: repository root.
# The Python package is `aentazo`; the agent registry (config/), prompts and the typed contracts
# (packages/contracts) are copied under CONTENT_ROOT and read at runtime.
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CONTENT_ROOT=/srv/aentazo \
    SITE_ROOT=/data/site \
    ARTIFACTS_DIR=/data/artifacts \
    FETCH_CACHE_DIR=/data/cache \
    BACKUP_DIR=/data/backups

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates tini \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 aentazo

WORKDIR /app
# Dependency layer cache: install the dependencies with an empty package first.
COPY apps/api/pyproject.toml ./
RUN mkdir -p aentazo && touch aentazo/__init__.py && pip install . && rm -rf aentazo build *.egg-info

COPY apps/api/ ./
RUN pip install --no-deps . && chmod +x /app/docker-entrypoint.sh

# Runtime data the agents read: registry (teams, agents, sub-agents, cities, sample), prompts, contracts.
COPY config/ /srv/aentazo/config/
COPY prompts/ /srv/aentazo/prompts/
COPY packages/contracts/ /srv/aentazo/packages/contracts/

RUN mkdir -p /data/site /data/artifacts /data/cache /data/backups \
    && chown -R aentazo:aentazo /data
USER aentazo

EXPOSE 8000
ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker-entrypoint.sh"]
CMD ["api"]
