from fastapi.testclient import TestClient

from geneacine.app import create_app


def test_health_answers():
    client = TestClient(create_app(), base_url="http://127.0.0.1")
    assert client.get("/api/health").json() == {"status": "ok"}


def test_unknown_host_is_refused():
    client = TestClient(create_app(), base_url="http://evil.example")
    assert client.get("/api/health").status_code == 400
