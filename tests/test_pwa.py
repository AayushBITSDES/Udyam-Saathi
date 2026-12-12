"""Installing the app: the manifest route, its icons, the code in start_url, and the head tags."""

from pathlib import Path

from app.main import web_manifest

WEB = Path(__file__).resolve().parents[1] / "web"


def test_manifest_has_the_fields_and_icons_a_phone_needs(ws_client, monkeypatch):
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    with ws_client() as client:
        response = client.get("/manifest.webmanifest")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/manifest+json")
    assert response.headers["cache-control"] == "no-cache"
    manifest = response.json()
    assert manifest["id"] == "/" and manifest["scope"] == "/"
    assert manifest["name"] == "Udyam Saathi" and manifest["short_name"] == "Udyam Saathi"
    assert manifest["display"] == "standalone" and manifest["orientation"] == "portrait"
    assert manifest["background_color"] == "#f1f5f9" and manifest["theme_color"] == "#f9f9f9"
    assert manifest["start_url"] == "/"
    assert manifest["description"].startswith("Prepare your Udyam registration by voice")
    assert [(icon["sizes"], icon["purpose"]) for icon in manifest["icons"]] == [
        ("192x192", "any"), ("512x512", "any"), ("192x192", "maskable"), ("512x512", "maskable"),
    ]


def test_every_manifest_icon_is_on_disk_and_served(ws_client):
    with ws_client() as client:
        manifest = client.get("/manifest.webmanifest").json()
        for icon in manifest["icons"]:
            assert icon["type"] == "image/png" and icon["src"].startswith("assets/app/")
            assert (WEB / icon["src"]).is_file()
            served = client.get("/" + icon["src"])
            assert served.status_code == 200
            assert served.headers["content-type"].startswith("image/png")


def test_start_url_stays_plain_without_an_access_code(ws_client, monkeypatch):
    monkeypatch.delenv("ACCESS_CODE", raising=False)
    with ws_client() as client:
        assert client.get("/manifest.webmanifest?code=tiffin-42").json()["start_url"] == "/"


def test_start_url_carries_a_valid_access_code(ws_client, monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "tiffin 42/x")
    with ws_client() as client:
        good = client.get("/manifest.webmanifest", params={"code": "tiffin 42/x"}).json()
        wrong = client.get("/manifest.webmanifest", params={"code": "tiffin-42"}).json()
        missing = client.get("/manifest.webmanifest").json()
    assert good["start_url"] == "/?code=tiffin%2042%2Fx"
    assert wrong["start_url"] == "/" and missing["start_url"] == "/"


def test_an_invalid_code_is_never_echoed_in_the_manifest(monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "tiffin-42")
    assert web_manifest("guess")["start_url"] == "/"


def test_index_head_links_the_manifest_and_sets_the_theme(ws_client):
    page = (WEB / "index.html").read_text()
    assert '<link rel="manifest" id="manifest-link" href="manifest.webmanifest">' in page
    assert '<meta name="theme-color" content="#f9f9f9">' in page
    assert '<link rel="apple-touch-icon" href="assets/app/apple-touch-icon.png">' in page
    assert 'rel="icon" href="assets/app/icon.svg"' in page
    with ws_client() as client:
        served = client.get("/")
    assert served.status_code == 200 and "manifest-link" in served.text
