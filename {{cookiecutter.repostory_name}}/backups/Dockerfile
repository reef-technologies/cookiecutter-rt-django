FROM postgres:17
WORKDIR /root
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/
COPY --from=getsentry/sentry-cli:3.8.2 /bin/sentry-cli /bin/
RUN apt-get update && apt-get install -y cron zstd supervisor
COPY supervisord.conf /etc/supervisor/supervisord.conf
COPY --chmod=0644 cron.d/backup /etc/cron.d/backup
COPY bin ./
RUN uv venv && uv pip install -r requirements.txt

# The commit lets a scan of the running image tell which code it was built from. Declared after
# the last RUN, so that a new commit does not rebuild the layers above.
ARG GIT_SHA=unknown
LABEL org.opencontainers.image.revision="${GIT_SHA}"

CMD ["/usr/bin/supervisord", "-c", "/etc/supervisor/supervisord.conf"]