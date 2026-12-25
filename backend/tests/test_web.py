import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.web import Website


def test_password_protects_everything_except_the_health_check(client, monkeypatch):
    assert client.get("/api/config").status_code == 200
    monkeypatch.setenv("APP_PASSWORD", "pässword:1")
    for path in ("/api/config", "/api/history", "/docs", "/openapi.json", "/"):
        r = client.get(path)
        assert r.status_code == 401 and r.headers["www-authenticate"].startswith("Basic")
    assert client.post("/api/migrations", json={"name": "x", "actor": "y"}).status_code == 401
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/api/config", auth=("anyone", "wrong")).status_code == 401
    assert client.get("/api/config", auth=("anyone", "pässword:1".encode())).status_code == 200


@pytest.mark.parametrize("header", ["Basic", "Basic !!!", "Bearer x", "Basic eA==", ""])
def test_malformed_credentials_are_refused(client, monkeypatch, header):
    monkeypatch.setenv("APP_PASSWORD", "secret")
    assert client.get("/api/config", headers={"Authorization": header}).status_code == 401


def test_app_will_not_start_online_without_a_password(client, monkeypatch):
    from app.main import app
    monkeypatch.setenv("RENDER", "true")
    with pytest.raises(RuntimeError, match="APP_PASSWORD"):
        with TestClient(app):
            pass
    monkeypatch.setenv("APP_PASSWORD", "secret")
    with TestClient(app) as online:
        assert online.get("/healthz").status_code == 200


def test_website_opens_on_any_page_but_not_outside_its_folder(tmp_path):
    (tmp_path / "secret.txt").write_text("secret")
    site = tmp_path / "dist"
    site.mkdir()
    (site / "index.html").write_text("home")
    app = FastAPI()
    app.mount("/", Website(directory=site, html=True))
    web = TestClient(app)
    assert web.get("/").text == web.get("/mapping").text == "home"
    assert web.get("/api/unknown").status_code == 404
    for path in ("/..%2fsecret.txt", "/%5c..%5csecret.txt", "/../secret.txt"):
        assert "secret" not in web.get(path).text
