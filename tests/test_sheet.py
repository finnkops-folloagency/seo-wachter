"""De productie-werkplek (Google Sheet) tegen een nagebootste Sheets-API."""

import re
from datetime import date, timedelta

from seowachter.config import ClientConfig
from seowachter.fetch import Fetcher
from seowachter.runner import run_client
from seowachter.sinks.sheet import SheetState, SheetWorkspace
from seowachter.sync import ST_FIXED


class FakeSheets:
    def __init__(self):
        self.tabs: dict[str, list[list[str]]] = {"Blad1": []}
        self.hidden: set[str] = set()

    def sheets_meta(self, sid):
        return {"sheets": [{"properties": {"title": t, "sheetId": i}} for i, t in enumerate(self.tabs)]}

    def sheets_batch_update(self, sid, reqs):
        replies = []
        for r in reqs:
            if "addSheet" in r:
                props = r["addSheet"]["properties"]
                self.tabs[props["title"]] = []
                if props.get("hidden"):
                    self.hidden.add(props["title"])
                replies.append({"addSheet": {"properties": {"sheetId": len(self.tabs)}}})
        return {"replies": replies}

    @staticmethod
    def _tab(rng):
        return re.match(r"'(.+)'!", rng).group(1)

    def sheets_put(self, sid, rng, values):
        tab = self._tab(rng)
        rows = self.tabs[tab]
        m = re.search(r"!([A-Z]+)(\d+)", rng)
        col = 0
        for ch in m.group(1):
            col = col * 26 + (ord(ch) - 64)
        col -= 1
        start = int(m.group(2)) - 1
        while len(rows) < start + len(values):
            rows.append([])
        for i, v in enumerate(values):
            row = list(rows[start + i])
            while len(row) < col:
                row.append("")
            row[col:col + len(v)] = [str(x) for x in v]
            rows[start + i] = row

    def sheets_clear(self, sid, rng):
        tab = self._tab(rng)
        self.tabs[tab] = self.tabs[tab][:1]

    def sheets_get(self, sid, rng):
        return [r for r in self.tabs[self._tab(rng)]]


def test_sheet_end_to_end(site):
    g = FakeSheets()
    cfg = ClientConfig(slug="t", name="T", site=site.base, key_pages=["/categorie"], sheet_id="abc",
                       mode="auto", auto_publish=["pagina_fout"])
    day = date(2026, 12, 1)

    site.page("/categorie", status=404)
    ws = SheetWorkspace(g, "abc")
    run_client(cfg, ws, SheetState(ws), today=day, fetcher=Fetcher(delay=0, timeout=5))
    assert {"Acties", "Te beoordelen", "SEO-wachter details", "_Geheugen"} <= set(g.tabs)
    assert "_Geheugen" in g.hidden
    assert g.tabs["Acties"][1][2].startswith("Herstel 1 belangrijke")

    # volgende dag, nieuwe objecten: alles moet uit de sheet zelf komen (geen lokaal geheugen)
    site.page("/categorie")
    ws2 = SheetWorkspace(g, "abc")
    run_client(cfg, ws2, SheetState(ws2), today=day + timedelta(days=1), fetcher=Fetcher(delay=0, timeout=5))
    acties = ws2.read("Acties")
    assert acties[0]["Status"] == ST_FIXED
