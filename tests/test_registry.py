"""Register, gesplitste werkplek (klantsheet + intern werkbestand) en koppelcheck."""

from datetime import date

import pytest

from seowachter import koppelcheck
from seowachter.fetch import Fetcher
from seowachter.registry import COLUMNS, Registry, RegistryRow
from seowachter.runner import run_client
from seowachter.sinks.sheet import SheetState, SheetWorkspace
from tests.test_sheet import FakeSheets


class MultiSheets:
    """Meerdere spreadsheets achter één nagebootste client; per ID een FakeSheets."""

    def __init__(self, books: dict[str, FakeSheets]):
        self.books = books
        self.denied: set[str] = set()

    def _b(self, sid):
        if sid in self.denied or sid not in self.books:
            raise RuntimeError("403 forbidden")
        return self.books[sid]

    def sheets_meta(self, sid): return self._b(sid).sheets_meta(sid)
    def sheets_batch_update(self, sid, r): return self._b(sid).sheets_batch_update(sid, r)
    def sheets_put(self, sid, rng, v): return self._b(sid).sheets_put(sid, rng, v)
    def sheets_clear(self, sid, rng): return self._b(sid).sheets_clear(sid, rng)
    def sheets_get(self, sid, rng): return self._b(sid).sheets_get(sid, rng)


def register_book(rows: list[dict]) -> FakeSheets:
    b = FakeSheets()
    b.tabs = {"Klanten": [COLUMNS] + [[r.get(c, "") for c in COLUMNS] for r in rows],
              "Instellingen": [["Sleutel", "Waarde"], ["service_account_email", "wachter@follo.iam.gserviceaccount.com"]]}
    return b


def test_registerrij_naar_config():
    row = RegistryRow(2, {"ID": "gazonplus", "Klant": "Gazonplus", "Website": "www.gazonplus.nl",
                          "GA4 property": "properties/398680404", "Direct naar klant": "pagina_fout, site_onbereikbaar",
                          "Vaste pagina's": "/\n/graszaad", "Actief": "Ja", "Modus": "Auto"})
    cfg = row.to_config()
    assert cfg.site == "https://www.gazonplus.nl"
    assert cfg.ga4_property == "398680404"
    assert cfg.auto_publish == ["pagina_fout", "site_onbereikbaar"]
    assert cfg.key_pages == ["/", "/graszaad"] and cfg.mode == "auto" and row.active


def test_status_schrijven_raakt_alleen_statuskolommen():
    book = register_book([{"ID": "a", "Klant": "A", "Actief": "Ja"}, {"ID": "b", "Klant": "B", "Actief": "Ja"}])
    g = MultiSheets({"reg": book})
    reg = Registry(g, "reg")
    row_b = reg.rows()[1]
    reg.write_status(row_b, {"Open acties": "4"})
    rows = {r.values["ID"]: r.values for r in reg.rows()}
    assert rows["b"]["Open acties"] == "4" and rows["b"]["Klant"] == "B"
    assert rows["a"]["Open acties"] == ""


def test_gesplitste_werkplek_en_gid(site):
    klant = FakeSheets()
    klant.tabs = {"Roadmap": [["Onderwerp"], ["Iets van de klant"]], "SEO-acties": []}
    intern = FakeSheets()
    g = MultiSheets({"klant": klant, "intern": intern})
    from seowachter.config import ClientConfig

    cfg = ClientConfig(slug="t", name="T", site=site.base, key_pages=["/categorie"], sheet_id="klant",
                       sheet_tab_id="1", intern_sheet_id="intern", mode="review")
    site.page("/categorie", status=404)
    ws = SheetWorkspace(g, "klant", "1", "intern")
    run_client(cfg, ws, SheetState(ws), today=date(2026, 12, 1), fetcher=Fetcher(delay=0, timeout=5))

    assert klant.tabs["Roadmap"] == [["Onderwerp"], ["Iets van de klant"]]  # onaangeroerd
    assert "Te beoordelen" not in klant.tabs and "_Geheugen" not in klant.tabs  # intern blijft intern
    assert any("foutmelding" in r[2] for r in intern.tabs["Te beoordelen"][1:])
    assert "SEO-wachter details" in klant.tabs


def test_weigert_tabblad_met_andere_gegevens():
    klant = FakeSheets()
    klant.tabs = {"Roadmap": [["Onderwerp"], ["Iets van de klant"]]}
    with pytest.raises(ValueError, match="andere gegevens"):
        SheetWorkspace(MultiSheets({"klant": klant}), "klant", "0")


class FakeGoogle(MultiSheets):
    def __init__(self, books, gsc_ok=True, ga4_ok=True):
        super().__init__(books)
        self.gsc_ok, self.ga4_ok = gsc_ok, ga4_ok

    def sitemaps(self, site):
        if not self.gsc_ok:
            raise RuntimeError("403 User does not have sufficient permission")
        return []

    def daily_sessions(self, prop, days=35):
        if not self.ga4_ok:
            raise RuntimeError("403 PERMISSION_DENIED")
        return {}


def test_koppelcheck_schrijft_begrijpelijke_status(site):
    book = register_book([{"ID": "k", "Klant": "K", "Website": site.base, "Search Console": "sc-domain:k.nl",
                           "GA4 property": "123", "Klantsheet ID": "klant", "Actief": "Ja"}])
    g = FakeGoogle({"reg": book, "klant": FakeSheets()}, gsc_ok=False)
    assert koppelcheck.run(g, "reg") == 1
    v = Registry(g, "reg").rows()[0].values
    assert v["Koppeling Search Console"].startswith("Voeg wachter@follo.iam.gserviceaccount.com toe")
    assert v["Koppeling GA4"] == "OK" and v["Koppeling klantsheet"] == "OK" and v["Koppeling website"] == "OK"

    g.gsc_ok = True
    koppelcheck.run(g, "reg")
    assert Registry(g, "reg").rows()[0].values["Koppeling Search Console"] == "OK"
    assert koppelcheck.run(g, "reg") == 0  # alles OK: het uurlijkse rondje slaat deze klant over

class ReadOnlyGoogle(FakeGoogle):
    """Service account kan de klantsheet lezen (bv. via 'iedereen met de link') maar niet schrijven."""

    def sheets_put(self, sid, rng, v):
        if sid == "klant":
            raise RuntimeError("403 The caller does not have permission")
        return super().sheets_put(sid, rng, v)

    def sheets_batch_update(self, sid, r):
        if sid == "klant":
            raise RuntimeError("403 The caller does not have permission")
        return super().sheets_batch_update(sid, r)


def test_koppelcheck_ziet_alleen_leesrechten(site):
    book = register_book([{"ID": "k", "Klant": "K", "Website": site.base, "Klantsheet ID": "klant", "Actief": "Ja"}])
    g = ReadOnlyGoogle({"reg": book, "klant": FakeSheets()})
    koppelcheck.run(g, "reg")
    v = Registry(g, "reg").rows()[0].values
    assert "niet schrijven" in v["Koppeling klantsheet"]


def test_koppelcheck_zet_tabbladen_klaar(site):
    book = register_book([{"ID": "k", "Klant": "K", "Website": site.base, "Klantsheet ID": "klant", "Actief": "Ja"}])
    klant = FakeSheets()
    g = FakeGoogle({"reg": book, "klant": klant})
    koppelcheck.run(g, "reg")
    assert Registry(g, "reg").rows()[0].values["Koppeling klantsheet"] == "OK"
    assert klant.tabs["Acties"][0][0] == "ID"  # kolommen staan er direct na de onboarding
