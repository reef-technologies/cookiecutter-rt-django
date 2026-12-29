#!/bin/bash
set -eux

{% if cookiecutter.deployment_type != 'aws' %}
rm -rf devops/tf devops/scripts
{% endif %}

{% if not cookiecutter.rt_security_collector %}
rm -f bin/rt-security-collector.sh
{% endif %}

find . -type d -empty -delete
uvx ruff format .
uvx ruff check --fix .
