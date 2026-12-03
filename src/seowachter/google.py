"""Dunne laag over de gratis Google-API's (Search Console, URL Inspection, GA4 Data, Sheets).

Eén service account voor heel Follo. Per klant voegt de consultant dat e-mailadres toe als
gebruiker in Search Console en GA4, en deelt hij de sheet. Geen OAuth per persoon.
Direct REST in plaats van de zware Google-clientbibliotheken: minder afhankelijkheden.
"""

from __future__ import annotations

import json
import os
from datetime import date, timedelta
from urllib.parse import quote

SCOPES = [
    "https://www.googleapis.com/auth/webmasters.readonly",
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/spreadsheets",
]


class GoogleError(RuntimeError):
    pass


class GoogleClient:
    def __init__(self, session):
        self.s = session

    @classmethod
    def from_env(cls, var: str = "GOOGLE_SERVICE_ACCOUNT_JSON") -> "GoogleClient | None":
        from google.auth.transport.requests import AuthorizedSession

        raw = os.environ.get(var, "").strip()
        if raw:  # oude manier: JSON-sleutel als GitHub Secret
            from google.oauth2 import service_account

            creds = service_account.Credentials.from_service_account_info(json.loads(raw), scopes=SCOPES)
            return cls(AuthorizedSession(creds))
        if os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            # sleutelloos: google-github-actions/auth zet dit bestand klaar via Workload Identity Federation
            import google.auth

            creds, _ = google.auth.default(scopes=SCOPES)
            return cls(AuthorizedSession(creds))
        return None

    def _call(self, method: str, url: str, **kw) -> dict:
        r = self.s.request(method, url, timeout=60, **kw)
        if r.status_code >= 400:
            raise GoogleError(f"{r.status_code} {url.split('?')[0]}: {r.text[:300]}")
        return r.json() if r.content else {}

    # Search Console
    def top_pages(self, site: str, limit: int, days: int = 28) -> list[str]:
        end = date.today() - timedelta(days=3)  # GSC-data loopt 2 à 3 dagen achter
        body = {
            "startDate": str(end - timedelta(days=days)),
            "endDate": str(end),
            "dimensions": ["page"],
            "rowLimit": limit,
            "type": "web",
        }
        url = f"https://www.googleapis.com/webmasters/v3/sites/{quote(site, safe='')}/searchAnalytics/query"
        rows = self._call("POST", url, json=body).get("rows", [])
        return [r["keys"][0] for r in rows]

    def inspect(self, site: str, page_url: str) -> dict:
        body = {"inspectionUrl": page_url, "siteUrl": site, "languageCode": "nl"}
        res = self._call("POST", "https://searchconsole.googleapis.com/v1/urlInspection/index:inspect", json=body)
        return res.get("inspectionResult", {}).get("indexStatusResult", {})

    def sitemaps(self, site: str) -> list[dict]:
        url = f"https://www.googleapis.com/webmasters/v3/sites/{quote(site, safe='')}/sitemaps"
        return self._call("GET", url).get("sitemap", [])

    # GA4
    def daily_sessions(self, property_id: str, days: int = 35) -> dict[str, int]:
        body = {
            "dateRanges": [{"startDate": f"{days}daysAgo", "endDate": "yesterday"}],
            "dimensions": [{"name": "date"}],
            "metrics": [{"name": "sessions"}],
            "limit": 100,
        }
        url = f"https://analyticsdata.googleapis.com/v1beta/properties/{property_id}:runReport"
        rows = self._call("POST", url, json=body).get("rows", [])
        return {r["dimensionValues"][0]["value"]: int(r["metricValues"][0]["value"]) for r in rows}

    # Sheets
    def sheets_get(self, sheet_id: str, rng: str) -> list[list[str]]:
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values/{quote(rng, safe='')}"
        return self._call("GET", url).get("values", [])

    def sheets_meta(self, sheet_id: str) -> dict:
        return self._call("GET", f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}?fields=sheets.properties")

    def sheets_batch_update(self, sheet_id: str, requests_: list[dict]) -> dict:
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}:batchUpdate"
        return self._call("POST", url, json={"requests": requests_})

    def sheets_put(self, sheet_id: str, rng: str, values: list[list]) -> dict:
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values/{quote(rng, safe='')}?valueInputOption=RAW"
        return self._call("PUT", url, json={"range": rng, "majorDimension": "ROWS", "values": values})

    def sheets_clear(self, sheet_id: str, rng: str) -> dict:
        url = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}/values/{quote(rng, safe='')}:clear"
        return self._call("POST", url, json={})
