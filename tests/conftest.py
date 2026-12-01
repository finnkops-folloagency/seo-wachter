"""Een nep-website op localhost waarvan elke test de bestanden kan aanpassen."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

HEALTHY_PAGE = """<!doctype html><html><head><title>{title}</title>
<link rel="canonical" href="{base}{path}"></head><body>ok</body></html>"""


class FakeSite:
    def __init__(self):
        self.files: dict[str, tuple[int, str, dict]] = {}
        self.force_status: int | None = None
        self.base = ""

    def page(self, path: str, title: str = "Pagina", status: int = 200, extra_head: str = "", headers=None):
        html = HEALTHY_PAGE.format(title=title, base=self.base, path=path).replace("</head>", extra_head + "</head>")
        self.files[path] = (status, html, {"Content-Type": "text/html", **(headers or {})})

    def raw(self, path: str, body: str, status: int = 200, ctype: str = "text/plain", headers=None):
        self.files[path] = (status, body, {"Content-Type": ctype, **(headers or {})})

    def healthy(self):
        self.files.clear()
        self.raw("/robots.txt", f"User-agent: *\nDisallow: /account/\nSitemap: {self.base}/sitemap.xml\n")
        urls = ["/", "/categorie", "/product-a", "/product-b"]
        for u in urls:
            self.page(u, title=f"Titel {u}")
        locs = "".join(f"<url><loc>{self.base}{u}</loc></url>" for u in urls)
        self.raw("/sitemap.xml", f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{locs}</urlset>', ctype="application/xml")


@pytest.fixture
def site():
    fake = FakeSite()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if fake.force_status:
                self.send_response(fake.force_status)
                self.end_headers()
                return
            status, body, headers = fake.files.get(self.path, (404, "niet gevonden", {"Content-Type": "text/html"}))
            self.send_response(status)
            for k, v in headers.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body.encode())

        def log_message(self, *a):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    fake.base = f"http://127.0.0.1:{server.server_address[1]}"
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    fake.healthy()
    yield fake
    server.shutdown()
