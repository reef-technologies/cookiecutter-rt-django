"""
This test file is here always to indicate that all dependencies were properly installed and the CI was able to run tests.
It also verifies if the healthcheck endpoint is functioning correctly
"""

from datetime import timedelta

import pytest
from django.utils.timezone import now
from freezegun import freeze_time


def test__setup(db, some):
    with freeze_time(now() - timedelta(days=1)):
        assert some == 1

    with pytest.raises(ZeroDivisionError):
        1 / 0


def test__alive_endpoint(client):
    response = client.get("/alive/")
    assert response.status_code == 200


@pytest.mark.parametrize(
    "route",
    [
        "/alive/",
        "/.well-known/security.txt",
        {% if cookiecutter.monitoring %}
        "/metrics",
        {% endif %}
    ],
)
def test__public_endpoints_do_not_require_login(client, settings, route):
    """They stay public in a project that turns on LoginRequiredMiddleware."""
    settings.SECURITY_TXT_CONTACTS = ["mailto:security@example.com"]
    after_authentication = settings.MIDDLEWARE.index("django.contrib.auth.middleware.AuthenticationMiddleware") + 1
    settings.MIDDLEWARE = [
        *settings.MIDDLEWARE[:after_authentication],
        "django.contrib.auth.middleware.LoginRequiredMiddleware",
        *settings.MIDDLEWARE[after_authentication:],
    ]

    assert client.get(route).status_code == 200
