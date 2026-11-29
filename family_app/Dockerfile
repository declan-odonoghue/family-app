# https://contributors.home-assistant.io/apps/guides/dockerfile/
# Supervisor no longer passes BUILD_FROM, so it has a pinned default.
ARG BUILD_FROM=ghcr.io/home-assistant/base-python:3.14-alpine3.24-2026.11.1

# ---- build: resolve dependencies from uv.lock into /opt/venv ----
FROM ${BUILD_FROM} AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

# ---- runtime: same base, just the venv (no uv, no sources, no tests) ----
FROM ${BUILD_FROM}
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    FAMILY_APP_DATA_DIR=/data
EXPOSE 8470
# The base image's ENTRYPOINT is S6 overlay's /init (hence `init: false` in config.yaml).
CMD ["python", "-m", "family_app"]

LABEL \
    io.hass.type="app" \
    org.opencontainers.image.title="Home Assistant App: Family app" \
    org.opencontainers.image.description="Private to-dos, shopping lists and recipes for two people." \
    org.opencontainers.image.source="https://github.com/declan-odonoghue/family-app" \
    org.opencontainers.image.licenses="MIT"
