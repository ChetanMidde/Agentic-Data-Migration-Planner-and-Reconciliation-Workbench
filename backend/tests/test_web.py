from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.web import Website


def test_health_check(client):
    assert client.get("/healthz").json() == {"status": "ok"}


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
