from datetime import UTC, timedelta

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.http import Http404, HttpRequest, HttpResponse
from django.utils.timezone import now

SECURITY_TXT_EXPIRES_IN = timedelta(days=180)


@login_not_required
def security_txt(request: HttpRequest) -> HttpResponse:
    if not settings.SECURITY_TXT_CONTACTS:
        raise Http404
    expires = settings.SECURITY_TXT_EXPIRES or now() + SECURITY_TXT_EXPIRES_IN
    lines = [f"Contact: {contact}" for contact in settings.SECURITY_TXT_CONTACTS]
    lines += [
        f"Expires: {expires.astimezone(UTC):%Y-%m-%dT%H:%M:%SZ}",
        f"Canonical: https://{request.get_host()}/.well-known/security.txt",
        "Preferred-Languages: en",
    ]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; charset=utf-8")
