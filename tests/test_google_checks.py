from datetime import date, timedelta

from seowachter.checks import Context
from seowachter.checks.google_checks import check_tracking, check_url_inspection
from seowachter.config import ClientConfig
from seowachter.fetch import Fetcher
from seowachter.state import JsonState

TODAY = date(2026, 12, 10)


class FakeGoogle:
    def __init__(self, sessions=None, inspections=None, quota_after=None):
        self.sessions = sessions or {}
        self.inspections = inspections or {}
        self.quota_after = quota_after
        self.calls = 0

    def daily_sessions(self, prop):
        return self.sessions

    def inspect(self, site, url):
        self.calls += 1
        if self.quota_after is not None and self.calls > self.quota_after:
            raise RuntimeError("429 quota exceeded")
        return self.inspections.get(url, {"verdict": "PASS"})


def ctx(tmp_path, google, **kw):
    cfg = ClientConfig(slug="t", name="T", site="https://example.nl", gsc_property="sc-domain:example.nl", ga4_property="1", **kw)
    return Context(client=cfg, fetcher=Fetcher(delay=0), state=JsonState(tmp_path / "s.json"), google=google)


def series(normal=500, last_two=None):
    out = {}
    for back in range(1, 36):
        d = TODAY - timedelta(days=back)
        out[d.strftime("%Y%m%d")] = normal
    if last_two is not None:
        for back in (1, 2):
            out[(TODAY - timedelta(days=back)).strftime("%Y%m%d")] = last_two
    return out


def test_tracking_normaal(tmp_path):
    run = check_tracking(ctx(tmp_path, FakeGoogle(series())), today=TODAY)
    assert run.ok and not run.findings


def test_tracking_uitval_twee_dagen(tmp_path):
    run = check_tracking(ctx(tmp_path, FakeGoogle(series(last_two=3))), today=TODAY)
    assert [f.check_id for f in run.findings] == ["tracking_uitval"]


def test_tracking_een_lage_dag_is_geen_alarm(tmp_path):
    s = series()
    s[(TODAY - timedelta(days=1)).strftime("%Y%m%d")] = 0  # GA4 kan nog verwerken
    assert not check_tracking(ctx(tmp_path, FakeGoogle(s)), today=TODAY).findings


def test_inspectie_vindt_niet_geindexeerd_en_canonical(tmp_path):
    g = FakeGoogle(inspections={
        "https://example.nl/a": {"verdict": "NEUTRAL", "coverageState": "Gecrawld - momenteel niet geïndexeerd"},
        "https://example.nl/b": {"verdict": "PASS", "googleCanonical": "https://example.nl/c", "userCanonical": "https://example.nl/b"},
    })
    c = ctx(tmp_path, g)
    c.key_urls = ["https://example.nl/a", "https://example.nl/b", "https://example.nl/d"]
    run = check_url_inspection(c)
    ids = {f.check_id: f for f in run.findings}
    assert ids["gsc_niet_geindexeerd"].urls == ["https://example.nl/a"]
    assert ids["gsc_canonical_afwijkend"].urls == ["https://example.nl/b"]


def test_inspectie_quota_verklaart_niets_opgelost(tmp_path):
    c = ctx(tmp_path, FakeGoogle(quota_after=1))
    c.key_urls = ["https://example.nl/a", "https://example.nl/b"]
    run = check_url_inspection(c)
    assert run.ok is False  # runner zal daardoor geen bestaande acties als opgelost markeren
