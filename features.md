# RT cookiecutter template selling points

## Main features

- Cookiecutter template allowing long term support using [Cruft](https://github.com/cruft/cruft) update mechanism
- [Docker](https://www.docker.com) and [docker compose](https://docs.docker.com/compose/) for easy & simple (c) development and deployment
- Latest [python](https://www.python.org) from 3.14 line
- Latest [Django](https://www.djangoproject.com) LTS release
- [Gunicorn](https://gunicorn.org) for running WSGI instances on prod
- [Uvicorn](https://www.uvicorn.org) for ASGI instances on prod
- [Nginx](https://www.nginx.com) as high-performance reverse proxy with automatic SSL certificate renewal
- [Postgres](https://www.postgresql.org) with [psycopg3](https://www.psycopg.org/psycopg3) for database
- Task management via [celery](https://docs.celeryproject.org) with scheduled tasks support (using celery-beat)
- Multiple workers & queues supported (if you need to divide / prioritize tasks and apply different levels of concurrency)

## Self-hosted configuration

- Persistent [redis](https://redis.io) for task management backend
- Celery task monitoring via [flower](https://flower.readthedocs.io/en/latest/)

## Cloud configuration options

- AWS support:
  terraform to deploy RDS, SQS, ELB etc
- Support for transaction-based database connection pooling

## Configuration

- [.env files](https://12factor.net/config) for configuration; preconfigured `.env` for both local and prod environments
- [django-debug-toolbar](https://django-debug-toolbar.readthedocs.io/en/latest/) (enabled for local environment) for debugging app performance
- [ipython](https://ipython.org) included for nice interactive django shell
- [django-extensions](https://django-extensions.readthedocs.io/en/latest/) for drawing graph of models and more

## Continuous integration

- Github Actions for CI/CD
- [nox](https://nox.thea.codes) for workflow automation
- [ruff](https://github.com/astral-sh/ruff) for linting & auto fixing python code
- [shellcheck](https://www.shellcheck.net) for linting & auto fixing shell scripts
- [pytest](https://docs.pytest.org) with xdist for efficient parallel testing

## Deployment

- [2-stage docker image build](https://docs.docker.com/develop/develop-images/multistage-build/) for clean app image
- Easy deployment based on `git push production master`
- Redeployment doesn't stop `db`, `redis` and `nginx` containers -> non-interrupted deployments
- Migrations are done during deployment, before application startup -> application won't be run on unmigrated database

## Security & performance

- Advisory security check ([rt-security](https://github.com/reef-technologies/rt-security#advisory-check)) on pull requests:
  known vulnerabilities in the lockfiles and secrets in new commits
- The same check on the production images, built and pulled:
  when a Dockerfile or the Compose file changes, and by hand before a deployment
- [CORS headers](https://en.wikipedia.org/wiki/Cross-origin_resource_sharing) preconfigured
- [CSP](https://en.wikipedia.org/wiki/Content_Security_Policy) integrated
- [BREACH attack](https://en.wikipedia.org/wiki/BREACH) mitigation
- Brotli compression support
- 0-RTT TLS 1.3 Early Data support
- [http/2](https://en.wikipedia.org/wiki/HTTP/2) support
- [TLS 1.2&1.3](https://en.wikipedia.org/wiki/Transport_Layer_Security) via [letsencrypt](https://letsencrypt.org) with auto-renewal
- Forward secrecy ciphers
- Overall ssllabs security class:
  A+ 100/100/90/90 (to keep compatibility with some older clients)
- Optional fingerprinting of users on backend and frontend sides
- [security.txt](https://www.rfc-editor.org/rfc/rfc9116) security vulnerabilities reporting channel
- Host collector for vulnerability scanning ([rt-security](https://github.com/reef-technologies/rt-security/tree/master/collector)), enabled with `rt_security_collector`:
  the deploy installs it on the host, where it updates itself; once a day it uploads a record of the host and the SBOMs of its running images with the login its logs already use

## Reliability

- Cost-efficient & secure automatic database backups
  - [B2](https://www.backblaze.com/b2/cloud-storage.html) cloud storage using a `writeFiles`-only key with and option to store them locally or send them over email
  - zstd compression for efficient storage & excellent speed for both backup and restore
- Scripted and repeatable procedure for restoring the system from a backup
- [Sentry](https://sentry.io) error tracking preconfigured
- Grafana for metrics, logs and traces (Grafana Loki + Tempo)
  - Prometheus for metrics collection
  - Grafana Loki for log aggregation with Alloy for log shipping
  - [OpenTelemetry](https://opentelemetry.io) traces shipped through Alloy to Grafana Tempo, with auto-instrumentation for Django, Celery, psycopg, redis, requests and urllib3
  - `trace_id`/`span_id` automatically injected into structured logs for one-click correlation between Loki and Tempo
  - Tail-sampling at collector level:
    keeps all errors, 5xx responses, slow traces (>1s) and mutating HTTP methods; baseline 5% probabilistic sample for the rest
  - nginx tracing via `ngx_otel_module` so the full request path (nginx → gunicorn/uvicorn → DB/Redis/external HTTP) lives in a single trace
  - Controlled by the `observability` flag (replaces the previous `log_aggregating` flag).
    Existing projects updating via `cruft update` should answer `yes` if they had `log_aggregating: yes` and also supply `traces_aggregator_url`.
  - Generic host dashboard section optimized for both VM and physical machines
  - PostgreSQL monitoring via [postgres\_exporter](https://github.com/prometheus-community/postgres_exporter), enabled with `monitoring`:
    instance health and resource usage from the default collectors, per-query calls/time/rows from `pg_stat_statements` (preloaded on the bundled `db`), read through a dedicated read-only `postgres_exporter` role.
    Exposed on the mTLS monitoring port as `/postgres-metrics/` and on `localhost:9187` in dev.
  - nginx-level dashboard section for http/ws statistics
  - Active monitoring dashboard (http ping)
  - Alert history dashboard
- Alertmanager for detecting issues and alerting
