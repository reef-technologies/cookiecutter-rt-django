#!/bin/sh
set -eu

# We assume that WORKDIR is defined in Dockerfile

PROMETHEUS_EXPORT_MIGRATIONS=0 ./manage.py wait_for_database --timeout 10
# this seems to be the only place to put this for AWS deployments to pick it up
PROMETHEUS_EXPORT_MIGRATIONS=0 ./manage.py migrate

# exec so gunicorn replaces the shell and receives the stop signal directly
exec gunicorn -c gunicorn.conf.py
