from django.http import HttpResponse

from {{cookiecutter.django_project_name}}.{{cookiecutter.django_default_app_name}}.middleware import ClientIPMiddleware


def test_client_ip_middleware_sets_address_for_unix_socket(rf):
    request = rf.get("/", REMOTE_ADDR="", HTTP_X_REAL_IP="198.51.100.10")

    response = ClientIPMiddleware(lambda request: HttpResponse(request.META["REMOTE_ADDR"]))(request)

    assert response.content == b"198.51.100.10"


def test_client_ip_middleware_keeps_tcp_peer_address(rf):
    request = rf.get("/", REMOTE_ADDR="127.0.0.1")

    response = ClientIPMiddleware(lambda request: HttpResponse(request.META["REMOTE_ADDR"]))(request)

    assert response.content == b"127.0.0.1"
