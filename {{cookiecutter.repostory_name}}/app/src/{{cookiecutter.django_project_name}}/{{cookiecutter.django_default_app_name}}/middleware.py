from django.http import HttpRequest
from django.utils.deprecation import MiddlewareMixin
from django_structlog.middlewares import RequestMiddleware

from .redaction import redact_query


class ClientIPMiddleware(MiddlewareMixin):
    def process_request(self, request: HttpRequest) -> None:
        # On the production Unix socket nginx supplies the address via X-Real-IP.
        if not request.META.get("REMOTE_ADDR"):
            request.META["REMOTE_ADDR"] = request.META.get("HTTP_X_REAL_IP", "")


class RedactedRequestMiddleware(RequestMiddleware):
    """django-structlog request logging with sensitive query values masked."""

    @staticmethod
    def format_request(request: HttpRequest) -> str:
        query = request.META.get("QUERY_STRING", "")
        sanitized_query = f"?{redact_query(query)}" if query else ""
        return f"{request.method} {request.path}{sanitized_query}"
