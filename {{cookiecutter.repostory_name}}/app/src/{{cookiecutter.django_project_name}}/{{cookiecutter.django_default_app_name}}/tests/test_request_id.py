import logging


def test_request_logs_use_the_request_id_from_nginx(client, caplog):
    logger_name = "django_structlog.middlewares.request"
    request_id = "764a43bd29fa649f47790793400e10da"
    with caplog.at_level(logging.INFO, logger=logger_name):
        response = client.get("/alive/", headers={"X-Request-ID": request_id})

    assert response.status_code == 200
    assert [
        (record.msg["event"], record.msg["request_id"]) for record in caplog.records if record.name == logger_name
    ] == [("request_started", request_id), ("request_finished", request_id)]
