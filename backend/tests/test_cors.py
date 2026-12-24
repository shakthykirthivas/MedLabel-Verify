"""CORS: only our own website may call the API from a browser."""
import pytest
from fastapi.testclient import TestClient

import main


@pytest.fixture()
def client():
    with TestClient(main.app) as c:
        yield c


def preflight(client, origin):
    return client.options("/upload", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                              "Access-Control-Request-Headers": "content-type"})


def test_live_site_is_allowed(client):
    r = preflight(client, "https://med-label-verify.vercel.app")
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "https://med-label-verify.vercel.app"


def test_local_development_is_allowed(client):
    r = preflight(client, "http://localhost:3000")
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_other_websites_are_refused(client):
    r = preflight(client, "https://evil.example.com")
    assert r.status_code == 400
    assert "access-control-allow-origin" not in r.headers


def test_normal_request_from_other_site_gets_no_cors_header(client):
    r = client.get("/rules", headers={"Origin": "https://evil.example.com"})
    assert "access-control-allow-origin" not in r.headers


def test_allowed_origins_from_environment(monkeypatch):
    monkeypatch.setenv("ALLOWED_ORIGINS", "https://a.example.com/, https://b.example.com")
    assert main.allowed_origins() == ["https://a.example.com", "https://b.example.com"]
    monkeypatch.setenv("ALLOWED_ORIGINS", " , ")
    assert main.allowed_origins() == main.DEFAULT_ORIGINS
    monkeypatch.delenv("ALLOWED_ORIGINS")
    assert main.allowed_origins() == main.DEFAULT_ORIGINS