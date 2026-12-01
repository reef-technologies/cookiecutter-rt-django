"""
Django settings for {{cookiecutter.django_project_name}} project.
"""

import inspect
import logging
{% if cookiecutter.use_celery %}
from datetime import UTC, datetime, timedelta
{% else %}
from datetime import UTC, datetime
{% endif %}
from functools import wraps
from typing import Any

import environ
import structlog
from structlog_sentry import SentryProcessor
{% if cookiecutter.observability %}
from {{cookiecutter.django_project_name}}.otel import add_otel_context_to_structlog, add_otel_resource_to_structlog
{% endif %}

{% if cookiecutter.use_celery %}
# from celery.schedules import crontab
from kombu import Queue
{% endif %}
from django.core.exceptions import ImproperlyConfigured
{% if cookiecutter.use_allauth %}
from django.urls import reverse_lazy
{% endif %}
from django.utils.log import CallbackFilter

root = environ.Path(__file__) - 2

env = environ.Env(DEBUG=(bool, False))

# .env file contents are not passed to docker image during build stage;
# this results in errors if you require some env var to be set, as if in "env('MYVAR')" -
# obviously it's not set during build stage, but you don't care and want to ignore that.
# To mitigate this, we set ENV_FILL_MISSING_VALUES=1 during build phase, and it activates
# monkey-patching of "environ" module, so that all unset variables get some default value
# and the library does not complain anymore
if env.bool("ENV_FILL_MISSING_VALUES", default=False):

    def patch(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if kwargs.get("default") is env.NOTSET:
                kwargs["default"] = {
                    bool: False,
                    int: 0,
                    float: 0.0,
                }.get(kwargs.get("cast"), None)

            return fn(*args, **kwargs)

        return wrapped

    for name, method in inspect.getmembers(env, predicate=inspect.ismethod):
        setattr(env, name, patch(method))

# read from the .env file if hasn't been sourced already
if env("ENV", default=None) is None:
    env.read_env(root("../../.env"))

ENV = env("ENV")

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = env("SECRET_KEY")

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = env("DEBUG")

ALLOWED_HOSTS = ["*"]

AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    {% if cookiecutter.use_allauth %}
    "allauth.account.auth_backends.AuthenticationBackend",
    {% endif %}
]

INSTALLED_APPS = [
    {% if cookiecutter.use_channels %}
    "daphne",
    {% endif %}
    {% if cookiecutter.monitoring %}
    "django_prometheus",
    {% endif %}
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django_extensions",
    "django_probes",
    "django_structlog",
    {% if cookiecutter.csp_enabled %}
    "csp",
    {% endif %}
    "constance",
    {% if cookiecutter.use_fingerprinting %}
    "fingerprint",
    {% endif %}
    {% if cookiecutter.use_rest_framework %}
    "rest_framework",
    "rest_framework.authtoken",
    "drf_spectacular",
    "drf_spectacular_sidecar",
    {% endif %}
    "{{cookiecutter.django_project_name}}.{{cookiecutter.django_default_app_name}}",

    {% if cookiecutter.use_allauth %}
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    {% for provider in cookiecutter.allauth_providers.split(",")|map("trim") %}
    "allauth.socialaccount.providers.{{ provider }}",
    {% endfor %}
    {% endif %}
]

{% if cookiecutter.monitoring %}
PROMETHEUS_EXPORT_MIGRATIONS = env.bool("PROMETHEUS_EXPORT_MIGRATIONS")
{% if cookiecutter.monitor_view_execution_time_in_django %}
PROMETHEUS_LATENCY_BUCKETS = (
    0.008,
    0.016,
    0.032,
    0.062,
    0.125,
    0.25,
    0.5,
    1.0,
    2.0,
    4.0,
    8.0,
    16.0,
    32.0,
    64.0,
    float("inf"),
)
{% endif %}
{% endif %}

MIDDLEWARE = [
    {% if cookiecutter.monitor_view_execution_time_in_django and cookiecutter.monitoring %}
    "django_prometheus.middleware.PrometheusBeforeMiddleware",
    {% endif %}
    "{{cookiecutter.django_project_name}}.{{cookiecutter.django_default_app_name}}.middleware.ClientIPMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    {% if cookiecutter.csp_enabled %}
    "csp.middleware.CSPMiddleware",
    {% endif %}
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django_structlog.middlewares.RequestMiddleware",
    {% if cookiecutter.use_allauth %}
    "allauth.account.middleware.AccountMiddleware",
    {% endif %}
    {% if cookiecutter.monitor_view_execution_time_in_django and cookiecutter.monitoring %}
    "django_prometheus.middleware.PrometheusAfterMiddleware",
    {% endif %}
]


if DEBUG_TOOLBAR := env.bool("DEBUG_TOOLBAR"):
    DEBUG_TOOLBAR_CONFIG = {"SHOW_TOOLBAR_CALLBACK": lambda _request: True}
    INSTALLED_APPS.append("debug_toolbar")
    MIDDLEWARE = ["debug_toolbar.middleware.DebugToolbarMiddleware"] + MIDDLEWARE

if CORS_ENABLED := env.bool("CORS_ENABLED"):
    INSTALLED_APPS.append("corsheaders")
    MIDDLEWARE = ["corsheaders.middleware.CorsMiddleware"] + MIDDLEWARE
    CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
    CORS_ALLOWED_ORIGIN_REGEXES = env.list("CORS_ALLOWED_ORIGIN_REGEXES", default=[])
    CORS_ALLOW_ALL_ORIGINS = env.bool("CORS_ALLOW_ALL_ORIGINS")

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
IPWARE_META_PRECEDENCE_ORDER = ("REMOTE_ADDR",)

{% if cookiecutter.csp_enabled %}
CONTENT_SECURITY_POLICY = {
    "EXCLUDE_URL_PREFIXES": env.tuple("CSP_EXCLUDE_URL_PREFIXES"),
    "DIRECTIVES": {
        "default-src": env.tuple("CSP_DEFAULT_SRC"),
        "script-src": env.tuple("CSP_SCRIPT_SRC"),
        "script-src-attr": env.tuple("CSP_SCRIPT_SRC_ATTR"),
        "script-src-elem": env.tuple("CSP_SCRIPT_SRC_ELEM"),
        "img-src": env.tuple("CSP_IMG_SRC"),
        "object-src": env.tuple("CSP_OBJECT_SRC"),
        "media-src": env.tuple("CSP_MEDIA_SRC"),
        "frame-src": env.tuple("CSP_FRAME_SRC"),
        "font-src": env.tuple("CSP_FONT_SRC"),
        "connect-src": env.tuple("CSP_CONNECT_SRC"),
        "style-src": env.tuple("CSP_STYLE_SRC"),
        "style-src-attr": env.tuple("CSP_STYLE_SRC_ATTR"),
        "style-src-elem": env.tuple("CSP_STYLE_SRC_ELEM"),
        "base-uri": env.tuple("CSP_BASE_URI"),
        "frame-ancestors": env.tuple("CSP_FRAME_ANCESTORS"),
        "form-action": env.tuple("CSP_FORM_ACTION"),
        "sandbox": env.tuple("CSP_SANDBOX"),
        "report-uri": env.str("CSP_REPORT_URI"),
        "report-to": env.str("CSP_REPORT_TO"),
        "manifest-src": env.tuple("CSP_MANIFEST_SRC"),
        "worker-src": env.tuple("CSP_WORKER_SRC"),
        "upgrade-insecure-requests": env.bool("CSP_UPGRADE_INSECURE_REQUESTS"),
        "require-trusted-types-for": env.tuple("CSP_REQUIRE_TRUSTED_TYPES_FOR"),
        "trusted-types": env.tuple("CSP_TRUSTED_TYPES"),
    },
}

CONTENT_SECURITY_POLICY_REPORT_ONLY = {
    "EXCLUDE_URL_PREFIXES": env.tuple("CSP_REPORT_ONLY_EXCLUDE_URL_PREFIXES"),
    "DIRECTIVES": {
        "default-src": env.tuple("CSP_REPORT_ONLY_DEFAULT_SRC"),
        "script-src": env.tuple("CSP_REPORT_ONLY_SCRIPT_SRC"),
        "script-src-attr": env.tuple("CSP_REPORT_ONLY_SCRIPT_SRC_ATTR"),
        "script-src-elem": env.tuple("CSP_REPORT_ONLY_SCRIPT_SRC_ELEM"),
        "img-src": env.tuple("CSP_REPORT_ONLY_IMG_SRC"),
        "object-src": env.tuple("CSP_REPORT_ONLY_OBJECT_SRC"),
        "media-src": env.tuple("CSP_REPORT_ONLY_MEDIA_SRC"),
        "frame-src": env.tuple("CSP_REPORT_ONLY_FRAME_SRC"),
        "font-src": env.tuple("CSP_REPORT_ONLY_FONT_SRC"),
        "connect-src": env.tuple("CSP_REPORT_ONLY_CONNECT_SRC"),
        "style-src": env.tuple("CSP_REPORT_ONLY_STYLE_SRC"),
        "style-src-attr": env.tuple("CSP_REPORT_ONLY_STYLE_SRC_ATTR"),
        "style-src-elem": env.tuple("CSP_REPORT_ONLY_STYLE_SRC_ELEM"),
        "base-uri": env.tuple("CSP_REPORT_ONLY_BASE_URI"),
        "frame-ancestors": env.tuple("CSP_REPORT_ONLY_FRAME_ANCESTORS"),
        "form-action": env.tuple("CSP_REPORT_ONLY_FORM_ACTION"),
        "sandbox": env.tuple("CSP_REPORT_ONLY_SANDBOX"),
        "report-uri": env.str("CSP_REPORT_ONLY_REPORT_URI"),
        "report-to": env.str("CSP_REPORT_ONLY_REPORT_TO"),
        "manifest-src": env.tuple("CSP_REPORT_ONLY_MANIFEST_SRC"),
        "worker-src": env.tuple("CSP_REPORT_ONLY_WORKER_SRC"),
        "upgrade-insecure-requests": env.bool("CSP_REPORT_ONLY_UPGRADE_INSECURE_REQUESTS"),
        "require-trusted-types-for": env.tuple("CSP_REPORT_ONLY_REQUIRE_TRUSTED_TYPES_FOR"),
        "trusted-types": env.tuple("CSP_REPORT_ONLY_TRUSTED_TYPES"),
    },
}
{% endif %}

ROOT_URLCONF = "{{cookiecutter.django_project_name}}.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [root("{{cookiecutter.django_project_name}}/templates")],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "{{cookiecutter.django_project_name}}.wsgi.application"
{% if cookiecutter.use_channels %}
ASGI_APPLICATION = "{{cookiecutter.django_project_name}}.asgi.application"
{% endif %}

DATABASES = {}
if env("DATABASE_POOL_URL"):  # DB transaction-based connection pool, such as one provided PgBouncer
    DATABASES["default"] = {
        **env.db_url("DATABASE_POOL_URL"),
        "DISABLE_SERVER_SIDE_CURSORS": True,  # prevents random cursor errors with transaction-based connection pool
    }
elif env("DATABASE_URL"):
    DATABASES["default"] = env.db_url("DATABASE_URL")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

{% if cookiecutter.use_rest_framework %}
REST_FRAMEWORK = {
    "DEFAULT_VERSIONING_CLASS": "rest_framework.versioning.URLPathVersioning",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.BasicAuthentication",
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAdminUser",
    ],
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
        "rest_framework.renderers.BrowsableAPIRenderer",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {"anon": "10/m", "user": "100/m"},
    # ClientIPMiddleware already sets REMOTE_ADDR for proxied requests.
    "NUM_PROXIES": 0,
    "DEFAULT_PAGINATION_CLASS": "{{cookiecutter.django_project_name}}.api.pagination.CursorPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}
SPECTACULAR_SETTINGS = {
    "SERVE_PERMISSIONS": [
        "rest_framework.permissions.IsAdminUser",
    ],
    "SWAGGER_UI_DIST": "SIDECAR",
    "SWAGGER_UI_FAVICON_HREF": "SIDECAR",
}
{% endif %}

# Internationalization
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_L10N = True
USE_TZ = True

# Static files (CSS, JavaScript, Images)
STATIC_URL = "/static/"
STATIC_ROOT = "/var/static"
MEDIA_URL = "/media/"
MEDIA_ROOT = env("MEDIA_ROOT")

# Security
# redirect HTTP to HTTPS
if env.bool("HTTPS_REDIRECT") and not DEBUG:
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = []  # type: ignore
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
else:
    SECURE_SSL_REDIRECT = False


def _parse_security_txt_expires(value: str) -> datetime | None:
    if not value:
        return None
    try:
        expires = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ImproperlyConfigured(f"SECURITY_TXT_EXPIRES must be an ISO 8601 date, e.g. 2027-10-01, got {value!r}") from exc
    return expires if expires.tzinfo else expires.replace(tzinfo=UTC)


SECURITY_TXT_CONTACTS = env.list("SECURITY_TXT_CONTACTS", default=[])
SECURITY_TXT_EXPIRES = _parse_security_txt_expires(env("SECURITY_TXT_EXPIRES", default=""))

{% if cookiecutter.use_channels %}
CHANNELS_BACKEND_URL = env("CHANNELS_BACKEND_URL")
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {
            "hosts": [{"address": CHANNELS_BACKEND_URL}],
        },
    },
}
{% endif %}

REDIS_HOST = env("REDIS_HOST", default="redis")
REDIS_PORT = env.int("REDIS_PORT", default=6379)
REDIS_URL = f"redis://{REDIS_HOST}:{REDIS_PORT}"
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": env("CACHE_URL", default=f"{REDIS_URL}/2"),
    },
}

CONSTANCE_BACKEND = "constance.backends.database.DatabaseBackend"
CONSTANCE_CONFIG: dict[str, tuple[Any, str, type]] = {
    # "PARAMETER": (default-value, "Help text", type),
}

{% if cookiecutter.use_celery %}
CELERY_BROKER_URL = env("CELERY_BROKER_URL")
CELERY_RESULT_BACKEND = env("CELERY_BROKER_URL")  # store results in Redis
CELERY_RESULT_EXPIRES = int(timedelta(days=1).total_seconds())  # time until task result deletion
CELERY_COMPRESSION = "gzip"  # task compression
CELERY_MESSAGE_COMPRESSION = "gzip"  # result compression
CELERY_SEND_EVENTS = True  # needed for worker monitoring
CELERY_BEAT_SCHEDULE = {  # type: ignore
    # 'task_name': {
    #     'task': "{{cookiecutter.django_project_name}}.{{cookiecutter.django_default_app_name}}.tasks.demo_task",
    #     'args': [2, 2],
    #     'kwargs': {},
    #     'schedule': crontab(minute=0, hour=0),
    #     'options': {"time_limit": 300},
    # },
}
CELERY_TASK_CREATE_MISSING_QUEUES = False
CELERY_TASK_QUEUES = (Queue("celery"), Queue("worker"), Queue("dead_letter"))
CELERY_TASK_DEFAULT_EXCHANGE = "celery"
CELERY_TASK_DEFAULT_ROUTING_KEY = "celery"
CELERY_TASK_ANNOTATIONS = {"*": {"acks_late": True, "reject_on_worker_lost": True}}
CELERY_TASK_ROUTES = {"*": {"queue": "celery"}}
CELERY_TASK_TIME_LIMIT = int(timedelta(minutes=5).total_seconds())
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER")
CELERY_WORKER_SEND_TASK_EVENTS = True
CELERY_TASK_SEND_SENT_EVENT = True
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_WORKER_PREFETCH_MULTIPLIER = env.int("CELERY_WORKER_PREFETCH_MULTIPLIER")
CELERY_BROKER_POOL_LIMIT = env.int("CELERY_BROKER_POOL_LIMIT")

DJANGO_STRUCTLOG_CELERY_ENABLED = True
{% endif %}

EMAIL_BACKEND = env("EMAIL_BACKEND")
EMAIL_FILE_PATH = env("EMAIL_FILE_PATH")
EMAIL_HOST = env("EMAIL_HOST")
EMAIL_PORT = env.int("EMAIL_PORT")
EMAIL_HOST_USER = env("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS")
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL")


class StructlogEnvProcessor:
    """ Add env vars to structlog event dict, so that they become part of all log messages. """

    def __init__(self, vars: list[str]):
        self.env_data = {
            var.lower(): value
            for var in vars
            if (value := env(var, default=None))
        }

    def __call__(self, logger, method_name, event_dict):
        return event_dict | self.env_data


LOGGING_ENV_VARS_PROCESSOR = StructlogEnvProcessor(vars=["INSTANCE_ID_SUBST"])

LOGGING_CALLSITE_PARAMETERS_PROCESSOR = structlog.processors.CallsiteParameterAdder([
    structlog.processors.CallsiteParameter.PATHNAME,
    structlog.processors.CallsiteParameter.FUNC_NAME,
    structlog.processors.CallsiteParameter.LINENO,
])

SENTRY_DSN = env("SENTRY_DSN")

LOGGING_SENTRY_PROCESSOR = SentryProcessor(
    active=bool(SENTRY_DSN),
    level=logging.INFO,
    event_level=logging.ERROR,
)

LOGGING_FOREIGN_PRE_CHAIN = [
    structlog.stdlib.add_log_level,
    structlog.stdlib.add_logger_name,
    LOGGING_ENV_VARS_PROCESSOR,
    structlog.processors.TimeStamper(fmt='iso'),
    structlog.processors.format_exc_info,
    LOGGING_CALLSITE_PARAMETERS_PROCESSOR,
    {% if cookiecutter.observability %}
    add_otel_resource_to_structlog,
    add_otel_context_to_structlog,
    {% endif %}
]


def _exclude_pidbox_notifications(record: logging.LogRecord) -> bool:
    return "pidbox received method" not in record.getMessage()


LOG_LEVEL = env.str("LOG_LEVEL", default="DEBUG" if ENV == "backend-dev" else "INFO").strip().upper()

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "console": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processor": structlog.dev.ConsoleRenderer(),
            "foreign_pre_chain": LOGGING_FOREIGN_PRE_CHAIN,
        },
        "json": {
            "()": structlog.stdlib.ProcessorFormatter,
            "processor": structlog.processors.JSONRenderer(),
            "foreign_pre_chain": LOGGING_FOREIGN_PRE_CHAIN,
        },
    },
    "filters": {
        "exclude_pidbox_notifications": {
            # these are notifications about Flower pinging workers
            "()": CallbackFilter,
            "callback": _exclude_pidbox_notifications,
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "console" if DEBUG else "json",
            "level": LOG_LEVEL,
        },
    },
    "root": {
        "handlers": ["console"],
        "level": LOG_LEVEL,
    },
    "loggers": {
        **{
            package_name: {
                "handlers": ["console"],
                "level": "INFO",
            }
            for package_name in (
                "django",
                "django_structlog.*",
                "celery",
                "celery.task",
                "celery.redirected",
                "parso",  # fix spamming DEBUG-level logs in manage.py shell and shell_plus.
            )
        },
        "psycopg.pq": {
            # only logs unavailable libs during psycopg initialization
            "propagate": False,
        },
    },
}

STRUCTLOG_CONFIGURATION: dict[str, Any] = dict(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.filter_by_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        LOGGING_ENV_VARS_PROCESSOR,
        LOGGING_CALLSITE_PARAMETERS_PROCESSOR,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.StackInfoRenderer(),
        LOGGING_SENTRY_PROCESSOR,
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        {% if cookiecutter.observability %}
        add_otel_resource_to_structlog,
        add_otel_context_to_structlog,
        {% endif %}
        structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
    ],
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)
structlog.configure(**STRUCTLOG_CONFIGURATION)


def _drop_structlog_duplicates[Entry](entry: Entry, hint: dict[str, Any]) -> Entry | None:
    """Drop Sentry entries already reported by LOGGING_SENTRY_PROCESSOR.

    structlog events also reach stdlib logging, but with `exc_info` already rendered to a string by
    `format_exc_info`. The Sentry logging integration would report them a second time, without a
    stacktrace and with the whole event dict (timestamp included) as the message, which makes Sentry
    treat every single occurrence as a separate issue. structlog marks such records by setting the
    `_logger` attribute on them.
    """
    record = hint.get("log_record")
    if isinstance(record, logging.LogRecord) and hasattr(record, "_logger"):
        return None
    return entry


# Sentry
if SENTRY_DSN:
    import sentry_sdk
    {% if cookiecutter.use_celery %}
    from sentry_sdk.integrations.celery import CeleryIntegration
    {% endif %}
    from sentry_sdk.integrations.django import DjangoIntegration
    from sentry_sdk.integrations.logging import LoggingIntegration, ignore_logger
    from sentry_sdk.integrations.redis import RedisIntegration

    sentry_sdk.init(  # type: ignore
        dsn=SENTRY_DSN,
        environment=ENV,
        before_send=_drop_structlog_duplicates,
        before_breadcrumb=_drop_structlog_duplicates,
        ignore_errors=[
            KeyboardInterrupt,
            SystemExit,
            BrokenPipeError,
        ],
        integrations=[
            DjangoIntegration(),
            {% if cookiecutter.use_celery %}
            CeleryIntegration(),
            {% endif %}
            RedisIntegration(),
            LoggingIntegration(
                level=logging.INFO,  # Capture info and above as breadcrumbs
                event_level=logging.ERROR,  # Send error events from log messages
            ),
        ],
    )
    ignore_logger("django.security.DisallowedHost")
    ignore_logger("django_structlog.celery.receivers")
    # DjangoIntegration already captures unhandled request exceptions.
    ignore_logger("django_structlog.middlewares.request")

{% if cookiecutter.use_allauth %}
LOGIN_URL = reverse_lazy("account_login")
LOGIN_REDIRECT_URL = "/"
ACCOUNT_ADAPTER = "{{cookiecutter.django_project_name}}.{{cookiecutter.django_default_app_name}}.adapters.AccountAdapter"
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ['email*', 'password1*', 'password2*']
ACCOUNT_EMAIL_VERIFICATION = "none"
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = False
ACCOUNT_CHANGE_EMAIL = False
ACCOUNT_MAX_EMAIL_ADDRESSES = 1
SOCIALACCOUNT_ADAPTER = "{{cookiecutter.django_project_name}}.{{cookiecutter.django_default_app_name}}.adapters.SocialAccountAdapter"
SOCIALACCOUNT_STAFF_EMAIL_DOMAIN = env("SOCIALACCOUNT_STAFF_EMAIL_DOMAIN")
SOCIALACCOUNT_PROVIDERS = {
    {% for provider in cookiecutter.allauth_providers.split(",")|map("trim") %}
    "{{ provider }}": {
        "APP": {
            {% if provider == "openid_connect" %}
            "client_id": "oidc",
            "name": env("OPENID_CONNECT_NICE_NAME"),
            {% else %}
            "client_id": env("{{ provider | upper }}_LOGIN_CLIENT_ID"),
            {% endif %}
            "secret": env("{{ provider | upper }}_LOGIN_SECRET"),
            {% if provider == "apple" %}
            "key": env("APPLE_LOGIN_KEY"),
            {% endif %}
            "settings": {
                {% if provider == "openid_connect" %}
                "server_url": env("OPENID_CONNECT_SERVER_URL"),
                {% elif provider == "microsoft" %}
                "tenant": "organizations",
                {% elif provider == "apple" %}
                "certificate_key": env("APPLE_LOGIN_CERTIFICATE_PRIVATE_KEY"),
                {% endif %}
            },
        },
        {% if cookiecutter.allauth_trust_external_emails %}
        # Trust that {{ provider|capitalize }} verifies that the users own the addresses that we get from the SSO flow.
        # This allows users to log in to any existing account with any configured provider if the email addresses match.
        "EMAIL_AUTHENTICATION": True,
        {% endif %}
    },
    {% endfor %}
}
{% endif %}
