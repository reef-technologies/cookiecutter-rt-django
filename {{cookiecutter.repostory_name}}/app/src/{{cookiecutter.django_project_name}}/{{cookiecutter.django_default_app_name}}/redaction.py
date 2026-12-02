"""Mask sensitive values in URLs before they reach logs and telemetry.

This module has no Django dependency, so the gunicorn configuration can import it.
Keep ``SENSITIVE_PARAMETER`` in sync with ``sensitive_query_pattern`` in the Alloy configuration.
"""

import re
from logging import LogRecord
from urllib.parse import unquote_plus

URL_REDACTION = "XXX"
SENSITIVE_PARAMETER = re.compile(
    r"(?:^|[^a-z0-9])(?:assertion|auth(?:orization|[_-]?token)?|bearer|code(?:[_-]?verifier)?|"
    r"credential|csrf[_-]?token|jwt|(?:(?:api|private)[_-]?)?key|next|nonce|oauth[_-]?verifier|otp|password|passwd|"
    r"redirect[_-]?(?:uri|url)|return[_-]?(?:to|url)|samlresponse|session(?:[_-]?id)?|sig(?:nature)?|state|"
    r"(?:(?:client|webhook)[_-]?)?secret|(?:(?:access|api|id|oauth|refresh)[_-]?)?token|url)(?:$|[^a-z0-9])",
    re.IGNORECASE,
)
_HTTP_PROTOCOL = re.compile(r"HTTP/[0-9]+(?:\.[0-9]+)?")


def redact_query(query: str) -> str:
    """Replace the values of sensitive query parameters, keeping names and other values."""
    parameters = []
    for parameter in query.split("&"):
        name, equals, value = parameter.partition("=")
        if equals and SENSITIVE_PARAMETER.search(unquote_plus(name)):
            value = URL_REDACTION
        parameters.append(f"{name}{equals}{value}")
    return "&".join(parameters)


def redact_url(url: str, *, query: str = "", has_fragment: bool = False) -> str:
    """Mask sensitive query values and any fragment in a URL or request target.

    ``query`` supplies the query string for a URL that was stored without one.
    """
    before_fragment, fragment, _ = url.partition("#")
    path, delimiter, embedded_query = before_fragment.partition("?")
    sanitized_query = f"?{redact_query(embedded_query if delimiter else query)}" if delimiter or query else ""
    fragment_marker = f"#{URL_REDACTION}" if fragment or has_fragment else ""
    return f"{path}{sanitized_query}{fragment_marker}"


def redact_request_line(request_line: str) -> str:
    """Mask a request line such as ``GET /path?query HTTP/1.1``."""
    if "?" not in request_line and "#" not in request_line:
        return request_line
    target, _, protocol = request_line.rpartition(" ")
    if target and _HTTP_PROTOCOL.fullmatch(protocol):
        return f"{redact_url(target)} {protocol}"
    return redact_url(request_line)


def redact_runserver_query(record: LogRecord) -> bool:
    # Django's development server puts the raw request line in the first argument.
    if isinstance(record.args, tuple) and record.args and isinstance(record.args[0], str):
        record.args = (redact_request_line(record.args[0]), *record.args[1:])
    return True
