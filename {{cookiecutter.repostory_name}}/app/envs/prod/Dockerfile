ARG BASE_IMAGE=python:3.14-slim

FROM $BASE_IMAGE AS base-image
LABEL builder=true

COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /uvx /bin/

WORKDIR /root/src/

COPY pyproject.toml uv.lock ./

# Enable bytecode compilation
ENV UV_COMPILE_BYTECODE=1
# Copy from the cache instead of linking since it's a mounted volume
ENV UV_LINK_MODE=copy

RUN apt-get update && apt-get install -y git
RUN --mount=type=cache,target=/root/.cache/uv \
	uv sync --frozen --no-install-project --no-dev --no-editable
COPY ./app/src/ ./app/envs/prod/entrypoint.sh ./app/envs/prod/gunicorn.conf.py /root/src/
{% if cookiecutter.use_celery %}
COPY ./app/envs/prod/celery-entrypoint.sh ./app/envs/prod/celery-healthcheck.sh /root/src/
{% endif %}
{% if cookiecutter.monitoring %}
COPY ./app/envs/prod/prometheus-cleanup.sh /root/src/
{% endif %}
RUN --mount=type=cache,target=/root/.cache/uv \
	uv sync --frozen --no-dev --no-editable

RUN ENV=prod ENV_FILL_MISSING_VALUES=1 SECRET_KEY=dummy uv run --no-sync python3 manage.py collectstatic --no-input --clear

FROM $BASE_IMAGE AS secondary-image
ARG GIT_SHA=unknown
LABEL builder=false
# The commit lets a scan of the running image tell which code it was built from.
LABEL org.opencontainers.image.revision="${GIT_SHA}"
{% if cookiecutter.use_celery and cookiecutter.use_flower %}

# wget is used by the celery-flower health check
RUN apt-get update \
	&& apt-get install -y wget \
	&& rm -rf /var/lib/apt/lists/*
{% endif %}

WORKDIR /root/src/
ENV PYTHONUNBUFFERED=1
ENV PATH="/root/src/.venv/bin:$PATH"
ENV GIT_SHA="${GIT_SHA}"
ENV OTEL_SERVICE_VERSION="${GIT_SHA}"

COPY --from=base-image /root/src/ /root/src/
# outside STATIC_ROOT, which the static files volume covers; entrypoint.sh copies them into it
COPY --from=base-image /var/static/ /root/static/
CMD ["./entrypoint.sh"]
