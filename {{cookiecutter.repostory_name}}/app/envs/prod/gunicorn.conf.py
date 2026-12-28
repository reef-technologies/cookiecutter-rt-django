import multiprocessing

import environ
{% if cookiecutter.monitoring %}
from prometheus_client import multiprocess
{% endif %}
{% if cookiecutter.observability %}
from {{cookiecutter.django_project_name}}.otel import setup_sdk_after_fork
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
{% else %}
wsgi_app = "{{ cookiecutter.django_project_name }}.wsgi:application"
access_log_format = '%({x-real-ip}i)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s" "%({x-request-id}i)s"'
{% endif %}
access_logfile = "-"
{% if cookiecutter.use_channels %}
worker_class = "uvicorn.workers.UvicornWorker"
{% endif %}


def pre_fork(server, worker):
    # With preload_app, the master loads the app and may query the database (e.g. to export unapplied
    # migrations). Close those connections{% if cookiecutter.use_channels %} and the pool{% endif %} so that workers do not inherit and share them.
    from django.apps import apps
    from django.db import connections

    if not apps.ready:
        return
    for connection in connections.all(initialized_only=True):
        connection.close()
        {% if cookiecutter.use_channels %}
        connection.close_pool()
        {% endif %}


{% if cookiecutter.monitoring %}
def child_exit(server, worker):
    multiprocess.mark_process_dead(worker.pid)
{% endif %}


{% if cookiecutter.observability %}
def post_fork(server, worker):
    setup_sdk_after_fork(service_name="app")
{% endif %}
