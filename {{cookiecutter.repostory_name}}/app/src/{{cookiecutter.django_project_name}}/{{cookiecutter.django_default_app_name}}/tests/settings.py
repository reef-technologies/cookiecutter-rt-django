from {{cookiecutter.django_project_name}} import settings as base_settings
from {{cookiecutter.django_project_name}}.settings import *  # noqa: F403

DEBUG_TOOLBAR = False
INSTALLED_APPS = [app for app in base_settings.INSTALLED_APPS if app != "debug_toolbar"]
MIDDLEWARE = [
    middleware
    for middleware in base_settings.MIDDLEWARE
    if middleware != "debug_toolbar.middleware.DebugToolbarMiddleware"
]
{% if cookiecutter.monitoring %}

PROMETHEUS_EXPORT_MIGRATIONS = False
{% endif %}
