import logging
import os
import subprocess
import sys
from collections.abc import Generator
from importlib import import_module
from pathlib import Path
from textwrap import dedent

import pytest
import sentry_sdk
import structlog
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.types import Event

from ...settings import _drop_structlog_duplicates


@pytest.fixture
def sentry_events(settings) -> Generator[list[Event]]:
    events: list[Event] = []
    client = sentry_sdk.Client(
        dsn="https://public@sentry.invalid/0",
        transport=events.append,
        default_integrations=False,
        integrations=[LoggingIntegration(level=logging.INFO, event_level=logging.ERROR)],
        before_send=_drop_structlog_duplicates,
        before_breadcrumb=_drop_structlog_duplicates,
    )
    processor = settings.LOGGING_SENTRY_PROCESSOR
    was_active = processor.active
    processor.active = True
    try:
        with sentry_sdk.isolation_scope() as scope:
            scope.set_client(client)
            yield events
    finally:
        processor.active = was_active


def test__settings__debug_toolbar_is_disabled(settings):
    assert not settings.DEBUG_TOOLBAR
    assert "debug_toolbar" not in settings.INSTALLED_APPS
    assert "debug_toolbar.middleware.DebugToolbarMiddleware" not in settings.MIDDLEWARE


@pytest.mark.parametrize(
    ("environment", "log_level", "expected_debug", "expected_info"),
    [
        ("backend-prod", None, False, True),
        ("backend-dev", None, True, True),
        ("backend-prod", " debug ", True, True),
        ("backend-prod", "WARNING", False, False),
    ],
)
def test_log_level_controls_application_output(environment, log_level, expected_debug, expected_info):
    script = dedent("""
        import logging

        import django

        django.setup()
        logging.getLogger("urllib3.connectionpool").debug("test HTTP debug message")
        logging.getLogger("celery.task").info("test worker info message")
        logging.getLogger("urllib3.connectionpool").warning("test HTTP warning message")
        """)
    env = {
        **os.environ,
        "DJANGO_SETTINGS_MODULE": "{{cookiecutter.django_project_name}}.settings",
        "ENV": environment,
        "DEBUG": "0",
    }
    env.pop("LOG_LEVEL", None)
    if log_level is not None:
        env["LOG_LEVEL"] = log_level
    result = subprocess.run(
        [sys.executable, "-c", script],
        cwd=Path(__file__).resolve().parents[3],
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=30,
    )

    assert ("test HTTP debug message" in result.stderr) is expected_debug
    assert ("test worker info message" in result.stderr) is expected_info
    assert "test HTTP warning message" in result.stderr


def test__settings__celery_beat_schedule(settings):
    """Ensure that CELERY_BEAT_SCHEDULE points to existing tasks"""

    if not hasattr(settings, "CELERY_BEAT_SCHEDULE"):
        pytest.skip("CELERY_BEAT_SCHEDULE is not defined")

    paths = {task["task"] for task in settings.CELERY_BEAT_SCHEDULE.values()}
    for path in paths:
        module_path, task_name = path.rsplit(".", maxsplit=1)
        try:
            module = import_module(module_path)
        except ImportError:
            pytest.fail(f"The module '{module_path}' does not exist")

        if not hasattr(module, task_name):
            pytest.fail(f"The task '{task_name}' does not exist in {module_path}")


def test__settings__structlog_exceptions_reach_sentry_with_stacktrace(sentry_events):
    logger = structlog.get_logger("test")

    try:
        raise ValueError("boom")
    except ValueError:
        logger.exception("task failed")

    assert [
        (value["type"], value["value"], bool(value["stacktrace"]["frames"]))
        for event in sentry_events
        for value in event["exception"]["values"]
    ] == [("ValueError", "boom", True)]
