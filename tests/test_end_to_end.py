"""Scenario's zoals ze in het echt gebeuren: release gaat mis, klant meldt gereed, developer lost op."""

from __future__ import annotations

from datetime import date, timedelta

from seowachter.config import ClientConfig
from seowachter.fetch import Fetcher
from seowachter.runner import run_client
from seowachter.sinks.local import LocalWorkspace
from seowachter.state import JsonState
from seowachter.sync import ST_ACCEPTED, ST_CLIENT_READY, ST_FIXED, ST_NEW, ST_NOT_FIXED, ST_OPEN, ST_REOPENED

DAY1 = date(2026, 12, 1)


def make(site, tmp_path, **kw):
    cfg = ClientConfig(slug="test", name="Testklant", site=site.base, key_pages=["/", "/categorie", "/product-a"], **kw)
    ws = LocalWorkspace(tmp_path)
    st = JsonState(tmp_path / "geheugen.json")
    return cfg, ws, st


def run(cfg, ws, st, day):
    return run_client(cfg, ws, st, google=None, today=day, fetcher=Fetcher(delay=0, timeout=5))


def actions(ws):
    return {r["Actie"]: r for r in ws.read("Acties")}


def test_gezonde_site_geeft_niets(site, tmp_path):
    cfg, ws, st = make(site, tmp_path)
    report = run(cfg, ws, st, DAY1)
    assert sum(len(r.findings) for r in report.runs) == 0
    assert ws.read("Acties") == [] and ws.read("Te beoordelen") == []


def test_mislukte_release_review_modus(site, tmp_path):
    cfg, ws, st = make(site, tmp_path, mode="review")
    run(cfg, ws, st, DAY1)
    site.raw("/robots.txt", "User-agent: *\nDisallow: /\n")
    site.page("/", extra_head='<meta name="robots" content="noindex">')
    report = run(cfg, ws, st, DAY1 + timedelta(days=1))

    review = ws.read("Te beoordelen")
    titles = {r["Actie"] for r in review}
    assert "Haal de blokkade voor zoekmachines uit robots.txt" in titles
    assert "Verwijder de noindex van de homepage" in titles
    assert "Robots.txt is gewijzigd" in titles  # interne melding voor de consultant
    assert ws.read("Acties") == []  # in review-modus komt niets ongefilterd bij de klant
    assert ws.read("Details") == []  # ook de URL's niet
    assert any(e.kind == "review" and e.severity.label == "Kritiek" for e in report.events)


def test_volledige_levenscyclus_auto_modus(site, tmp_path):
    cfg, ws, st = make(site, tmp_path, mode="auto", auto_publish=["pagina_fout", "sitemap_niet_200"])
    run(cfg, ws, st, DAY1)

    # dag 2: productpagina stuk (staat in key_pages én sitemap)
    site.page("/product-a", status=404)
    run(cfg, ws, st, DAY1 + timedelta(days=1))
    a = actions(ws)
    fout = a["Herstel 1 belangrijke pagina's die een foutmelding geven"]
    assert fout["Status"] == ST_NEW and fout["Prioriteit"] == "Kritiek"
    assert "product-a" in fout["Voorbeeld-URL's"]
    assert len(ws.read("Acties")) == 2  # één per type, niet per URL
    details = ws.read("Details")
    assert any(d["URL"].endswith("/product-a") for d in details)

    # dag 3: nog stuk, nieuw wordt open; klant zet hem (onterecht) op gereed
    run(cfg, ws, st, DAY1 + timedelta(days=2))
    rows = ws.read("Acties")
    assert all(r["Status"] == ST_OPEN for r in rows)
    for r in rows:
        r["Status"] = ST_CLIENT_READY
        r["Opmerking"] = "Is gefixt door ons"
    ws.write("Acties", list(rows[0].keys()), rows)

    # dag 4: tool verifieert: nog niet opgelost, opmerking van de klant blijft staan
    report = run(cfg, ws, st, DAY1 + timedelta(days=3))
    rows = ws.read("Acties")
    assert all(r["Status"] == ST_NOT_FIXED for r in rows)
    assert all(r["Opmerking"] == "Is gefixt door ons" for r in rows)
    assert any(e.kind == "nog_niet_opgelost" for e in report.events)

    # dag 5: echt opgelost
    site.page("/product-a", title="Terug")
    run(cfg, ws, st, DAY1 + timedelta(days=4))
    assert all(r["Status"] == ST_FIXED for r in ws.read("Acties"))

    # dag 6: regressie
    site.page("/product-a", status=500)
    report = run(cfg, ws, st, DAY1 + timedelta(days=5))
    assert actions(ws)["Herstel 1 belangrijke pagina's die een foutmelding geven"]["Status"] == ST_REOPENED
    assert any(e.kind == "heropend" for e in report.events)


def test_geblokkeerd_verklaart_niets_opgelost(site, tmp_path):
    cfg, ws, st = make(site, tmp_path, mode="auto", auto_publish=["pagina_fout"])
    site.page("/categorie", status=404)
    run(cfg, ws, st, DAY1)
    assert len(ws.read("Acties")) == 1

    site.force_status = 403  # firewall blokkeert ons
    run(cfg, ws, st, DAY1 + timedelta(days=1))
    rows = ws.read("Acties")
    assert rows[0]["Status"] != ST_FIXED  # niet onterecht "opgelost"
    review = {r["Actie"] for r in ws.read("Te beoordelen")}
    assert "Onze controle wordt geblokkeerd" in review


def test_consultant_besluiten(site, tmp_path):
    cfg, ws, st = make(site, tmp_path, mode="review")
    site.page("/categorie", status=404)
    site.page("/product-b", extra_head='<meta name="robots" content="noindex">')
    run(cfg, ws, st, DAY1)
    review = ws.read("Te beoordelen")
    for r in review:
        if "foutmelding" in r["Actie"]:
            r["Besluit (Doorzetten / Negeren)"] = "Doorzetten"
        elif "noindex-pagina" in r["Actie"]:
            r["Besluit (Doorzetten / Negeren)"] = "Negeren"
    ws.write("Te beoordelen", list(review[0].keys()), review)

    run(cfg, ws, st, DAY1 + timedelta(days=1))
    assert [r["Actie"] for r in ws.read("Acties")] == ["Herstel 1 belangrijke pagina's die een foutmelding geven"]
    assert not any("noindex-pagina" in r["Actie"] for r in ws.read("Te beoordelen"))

    # genegeerd blijft genegeerd, ook dagen later
    run(cfg, ws, st, DAY1 + timedelta(days=2))
    assert not any("noindex-pagina" in r["Actie"] for r in ws.read("Te beoordelen") + ws.read("Acties"))


def test_geaccepteerd_wordt_niet_aangeraakt(site, tmp_path):
    cfg, ws, st = make(site, tmp_path, mode="auto", auto_publish=["pagina_title_ontbreekt"])
    site.page("/categorie", title="")
    run(cfg, ws, st, DAY1)
    rows = ws.read("Acties")
    rows[0]["Status"] = ST_ACCEPTED
    ws.write("Acties", list(rows[0].keys()), rows)
    site.page("/categorie", title="Nu wel")
    run(cfg, ws, st, DAY1 + timedelta(days=1))
    assert ws.read("Acties")[0]["Status"] == ST_ACCEPTED


def test_sitemap_daling_en_maatwerk(site, tmp_path):
    cfg, ws, st = make(site, tmp_path, mode="auto", auto_publish=["sitemap_daling"], ignore_checks=["ai_crawlers_geblokkeerd"])
    site.raw("/robots.txt", f"User-agent: GPTBot\nDisallow: /\n\nUser-agent: *\nAllow: /\nSitemap: {site.base}/sitemap.xml\n")
    run(cfg, ws, st, DAY1)
    assert ws.read("Te beoordelen") == []  # AI-blokkade bewust genegeerd voor deze klant

    site.raw("/sitemap.xml", f'<?xml version="1.0"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>{site.base}/</loc></url></urlset>', ctype="application/xml")
    run(cfg, ws, st, DAY1 + timedelta(days=1))
    a = ws.read("Acties")
    assert a and a[0]["Actie"].startswith("Controleer waarom de sitemap")
