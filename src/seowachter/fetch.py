"""HTTP-ophalen met een herkenbare user-agent, nette snelheid en HTML-analyse van de <head>.

We halen alleen op wat nodig is: geen volledige crawl, geen rendering. Dat houdt het goedkoop
en snel, en belast de site van de klant nauwelijks.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import urljoin

import requests

from seowachter import __version__

USER_AGENT = f"Mozilla/5.0 (compatible; FolloSEOWachter/{__version__}; +https://follo.nl/seo-wachter)"
BLOCK_STATUSES = {401, 403, 429, 503}


@dataclass
class PageInfo:
    url: str
    final_url: str = ""
    status: int = 0
    redirected: bool = False
    elapsed_ms: int = 0
    error: str = ""
    noindex: bool = False
    canonical: str = ""
    title: str = ""
    headers: dict = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.status == 200 and not self.error


class _HeadParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.robots: list[str] = []
        self.canonical = ""
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        a = {k.lower(): (v or "") for k, v in attrs}
        if tag == "meta" and a.get("name", "").lower() in ("robots", "googlebot"):
            self.robots.append(a.get("content", "").lower())
        elif tag == "link" and "canonical" in a.get("rel", "").lower().split() and not self.canonical:
            self.canonical = a.get("href", "").strip()
        elif tag == "title" and not self.title:
            self._in_title = True

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data


def parse_head(html: str, base_url: str) -> tuple[bool, str, str]:
    p = _HeadParser()
    try:
        p.feed(html[:500_000])
    except Exception:  # kapotte HTML mag de check niet laten crashen
        pass
    noindex = any("noindex" in r or r.strip() == "none" for r in p.robots)
    canonical = urljoin(base_url, p.canonical) if p.canonical else ""
    return noindex, canonical, " ".join(p.title.split())


class Fetcher:
    def __init__(self, user_agent_suffix: str = "", delay: float = 0.25, timeout: float = 20.0):
        self.session = requests.Session()
        ua = USER_AGENT + (f" {user_agent_suffix}" if user_agent_suffix else "")
        self.session.headers.update({"User-Agent": ua, "Accept-Language": "nl,en;q=0.8"})
        self.delay = delay
        self.timeout = timeout
        self.requests_made = 0
        self.blocked = 0

    def get(self, url: str, allow_redirects: bool = True) -> requests.Response | None:
        if self.requests_made:
            time.sleep(self.delay)
        self.requests_made += 1
        try:
            r = self.session.get(url, timeout=self.timeout, allow_redirects=allow_redirects)
        except requests.RequestException:
            return None
        if r.status_code in BLOCK_STATUSES:
            self.blocked += 1
        return r

    def page(self, url: str) -> PageInfo:
        info = PageInfo(url=url)
        start = time.monotonic()
        r = self.get(url, allow_redirects=False)
        info.elapsed_ms = int((time.monotonic() - start) * 1000)
        if r is None:
            info.error = "geen verbinding"
            return info
        info.status = r.status_code
        info.headers = {k.lower(): v for k, v in r.headers.items()}
        if 300 <= r.status_code < 400:
            info.redirected = True
            info.final_url = urljoin(url, r.headers.get("Location", ""))
            return info
        info.final_url = url
        xrobots = info.headers.get("x-robots-tag", "").lower()
        if r.status_code == 200 and "html" in info.headers.get("content-type", "html"):
            noindex, canonical, title = parse_head(r.text, url)
            info.noindex = noindex or "noindex" in xrobots
            info.canonical = canonical
            info.title = title
        else:
            info.noindex = "noindex" in xrobots
        return info

    @property
    def looks_blocked(self) -> bool:
        """Meer dan de helft van de verzoeken geweigerd: dan zijn onze metingen niet betrouwbaar."""
        return self.requests_made >= 3 and self.blocked / self.requests_made > 0.5


def normalize(url: str) -> str:
    return url.split("#")[0].rstrip("/") or url
