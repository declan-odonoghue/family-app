from __future__ import annotations

import json
import re
import struct
from urllib.parse import urljoin


def head_link(html: str, rel: str) -> str:
    m = re.search(rf'<link rel="{rel}" href="([^"]+)"', html)
    assert m, f"no {rel} link"
    return m.group(1)


def png_size(data: bytes) -> tuple[int, int]:
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG"
    return struct.unpack(">II", data[16:24])


def test_pages_link_manifest_and_icons(client):
    page = client.get("login").text
    for rel in ("manifest", "icon", "apple-touch-icon"):
        assert "?v=" in head_link(page, rel)  # fingerprinted like other static files
    assert '<meta name="theme-color" content="#2f6f5e">' in page


def test_manifest_is_valid_and_points_at_the_app(client):
    page_url = "http://testserver/login"
    manifest_url = urljoin(page_url, head_link(client.get("login").text, "manifest"))
    r = client.get(manifest_url)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/manifest+json")
    m = json.loads(r.text)
    assert m["name"] == "Family app" and m["display"] == "standalone"
    # Relative to the manifest (static/...), "../" is the app's home page, also
    # behind a reverse proxy sub-path.
    assert urljoin(manifest_url, m["start_url"]) == "http://testserver/"
    assert urljoin(manifest_url, m["scope"]) == "http://testserver/"

    purposes = set()
    for icon in m["icons"]:
        r = client.get(urljoin(manifest_url, icon["src"]))
        assert r.status_code == 200, icon["src"]
        if icon["type"] == "image/png":
            w, h = png_size(r.content)
            assert f"{w}x{h}" == icon["sizes"], icon["src"]
        purposes.add(icon["purpose"])
    assert {"any", "maskable"} <= purposes
    sizes = {i["sizes"] for i in m["icons"]}
    assert {"192x192", "512x512"} <= sizes  # what Android needs to install it


def test_apple_touch_icon_is_180px(client):
    href = head_link(client.get("login").text, "apple-touch-icon")
    assert png_size(client.get(href).content) == (180, 180)
