import multiprocessing

import environ
{% if not cookiecutter.use_channels %}
from gunicorn.glogging import Logger
{% endif %}
{% if cookiecutter.monitoring %}
from prometheus_client import multiprocess
{% endif %}
{% if cookiecutter.observability %}
from {{cookiecutter.django_project_name}}.otel import setup_sdk_after_fork
{% endif %}
{% if not cookiecutter.use_channels %}
from {{cookiecutter.django_project_name}}.{{cookiecutter.django_default_app_name}}.redaction import (
    redact_query,
    redact_request_line,
    redact_url,
)
{% endif %}

env = environ.Env()

workers = env.int("GUNICORN_WORKERS", 2 * multiprocessing.cpu_count() + 1)
max_workers = env.int("GUNICORN_MAX_WORKERS", 0)
if max_workers > 0:
    workers = min(max_workers, workers)
threads = env.int("GUNICORN_THREADS", 1)
preload_app = env.bool("GUNICORN_PRELOAD_APP", True)
bind = "unix:/var/run/gunicorn/gunicorn.sock"
secure_scheme_headers = {"X-FORWARDED-PROTO": "https"}
forwarder_headers = ""
{% if cookiecutter.use_channels %}
wsgi_app = "{{ cookiecutter.django_project_name }}.asgi:application"
worker_class = "uvicorn.workers.UvicornWorker"
{% else %}
wsgi_app = "{{ cookiecutter.django_project_name }}.wsgi:application"
accesslog = "-"
access_log_format = '%({x-real-ip}i)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" "%({x-request-id}i)s"'


class QuerySafeLogger(Logger):
    """Gunicorn logger that masks sensitive query values in access and error logs."""

    def atoms(self, resp, req, environ, request_time):
        atoms = super().atoms(resp, req, environ, request_time)
        atoms["r"] = redact_request_line(atoms["r"])
        if atoms["q"]:
            atoms["q"] = redact_query(atoms["q"])
        # Format strings can also read the raw values through %({name}e)s and %({name}i)s.
        if isinstance(atoms.get("{raw_uri}e"), str):
            atoms["{raw_uri}e"] = redact_url(atoms["{raw_uri}e"])
        if isinstance(atoms.get("{query_string}e"), str):
            atoms["{query_string}e"] = redact_query(atoms["{query_string}e"])
        for key in ("f", "{referer}i", "{http_referer}e"):
            if isinstance(atoms.get(key), str) and atoms[key] != "-":
                atoms[key] = redact_url(atoms[key])
        return atoms

    def exception(self, msg, *args, **kwargs):
        # The worker error handler passes the raw request URI as the first argument.
        if msg == "Error handling request %s" and args and isinstance(args[0], str):
            args = (redact_url(args[0]), *args[1:])
        super().exception(msg, *args, **kwargs)


logger_class = QuerySafeLogger
{% endif %}


{% if cookiecutter.monitoring %}
def child_exit(server, worker):
    multiprocess.mark_process_dead(worker.pid)
{% endif %}


{% if cookiecutter.observability %}
def post_fork(server, worker):
    setup_sdk_after_fork(service_name="app")
{% endif %}
