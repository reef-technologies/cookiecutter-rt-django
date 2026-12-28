FROM postgres:17 AS builder
WORKDIR /root
COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/
ENV UV_PYTHON_INSTALL_DIR=/opt/python
COPY pyproject.toml ./
COPY src ./src
RUN uv sync --managed-python --no-dev --no-editable

FROM postgres:17
WORKDIR /root
RUN apt-get update && apt-get install -y cron jq
COPY --chmod=0644 cron.d/backup /etc/cron.d/backup
COPY --from=builder /opt/python /opt/python
COPY --from=builder /root/.venv /root/.venv
ENV PATH="/root/.venv/bin:${PATH}"

CMD ["bash", "-c", "umask 077 && declare -p DATABASE_URL S3_BUCKET AWS_DEFAULT_REGION AWS_ACCESS_KEY_ID AWS_SECRET_ACCESS_KEY SENTRY_DSN > /root/backup.env && exec cron -f"]
