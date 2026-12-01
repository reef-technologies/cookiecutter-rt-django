import logging
from io import StringIO

import pytest

from {{cookiecutter.django_project_name}}.{{cookiecutter.django_default_app_name}}.redaction import redact_query, redact_request_line, redact_url


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("code=test-secret&State=test-secret&page=2", "code=XXX&State=XXX&page=2"),
        ("%63ode=test-secret&code=test-secret", "%63ode=XXX&code=XXX"),
        ("access_token=test-secret&flag", "access_token=XXX&flag"),
        (
            "secret=test-secret&key=test-secret&private_key=test-secret&webhook_secret=test-secret"
            "&apiToken=test-secret&bearer=test-secret&password=test-secret&next=/test-secret",
            "secret=XXX&key=XXX&private_key=XXX&webhook_secret=XXX&apiToken=XXX&bearer=XXX&password=XXX&next=XXX",
        ),
        ("search=octocat&page=2&keyboard=1&tokens_count=3", "search=octocat&page=2&keyboard=1&tokens_count=3"),
        ("", ""),
    ],
)
def test_redact_query_masks_only_sensitive_values(query, expected):
    assert redact_query(query) == expected


@pytest.mark.parametrize(
    ("url", "kwargs", "expected"),
    [
        ("https://example.com/cb/?code=test-secret&page=2", {}, "https://example.com/cb/?code=XXX&page=2"),
        ("/cb/#access_token=test-secret", {}, "/cb/#XXX"),
        ("/cb/", {"query": "token=test-secret", "has_fragment": True}, "/cb/?token=XXX#XXX"),
        ("/cb/", {}, "/cb/"),
    ],
)
def test_redact_url(url, kwargs, expected):
    assert redact_url(url, **kwargs) == expected


@pytest.mark.parametrize(
    ("request_line", "expected"),
    [
        ("GET /alive/?code=test-secret&page=2 HTTP/1.1", "GET /alive/?code=XXX&page=2 HTTP/1.1"),
        ("GET /alive/?token=test-secret", "GET /alive/?token=XXX"),
        ("GET /alive/ HTTP/1.1", "GET /alive/ HTTP/1.1"),
    ],
)
def test_redact_request_line(request_line, expected):
    assert redact_request_line(request_line) == expected


def test_runserver_log_masks_sensitive_query_values():
    stream = StringIO()
    logger = logging.getLogger("django.server")
    handler = next(handler for handler in logger.handlers if handler.name == "django.server")
    original_stream = handler.setStream(stream)
    try:
        logger.info('"%s" %s %s', "GET /alive/?password=test-secret&page=2 HTTP/1.1", 200, 2)
    finally:
        handler.setStream(original_stream)

    assert '"GET /alive/?password=XXX&page=2 HTTP/1.1" 200 2' in stream.getvalue()
    assert "test-secret" not in stream.getvalue()


def test_request_logs_mask_sensitive_query_values(client, caplog):
    logger_name = "django_structlog.middlewares.request"
    with caplog.at_level(logging.INFO, logger=logger_name):
        response = client.get("/alive/", {"code": "test-secret", "page": "2"})

    assert response.status_code == 200
    assert [
        (record.msg["event"], record.msg["request"]) for record in caplog.records if record.name == logger_name
    ] == [("request_started", "GET /alive/?code=XXX&page=2"), ("request_finished", "GET /alive/?code=XXX&page=2")]
    assert "test-secret" not in caplog.text
