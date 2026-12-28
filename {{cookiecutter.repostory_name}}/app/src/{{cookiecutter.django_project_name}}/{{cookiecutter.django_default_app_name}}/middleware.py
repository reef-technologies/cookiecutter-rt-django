from django.http import HttpRequest
from django.utils.deprecation import MiddlewareMixin


class ClientIPMiddleware(MiddlewareMixin):
    def process_request(self, request: HttpRequest) -> None:
        # On the production Unix socket nginx supplies the address via X-Real-IP.
        if not request.META.get("REMOTE_ADDR"):
            request.META["REMOTE_ADDR"] = request.META.get("HTTP_X_REAL_IP", "")
