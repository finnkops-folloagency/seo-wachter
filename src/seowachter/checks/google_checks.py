"""Checks op Google-data: wat Google écht geïndexeerd heeft, sitemaps in Search Console, en of de tracking nog meet."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from statistics import mean

from seowachter.checks import Context
from seowachter.fetch import normalize
from seowachter.models import CheckRun, Finding, Severity


def _skip(name: str, why: str) -> CheckRun:
    return CheckRun(name=name, ok=False, error=why)


def check_url_inspection(ctx: Context) -> CheckRun:
    name = "gsc_inspectie"
    if not (ctx.google and ctx.client.gsc_property):
        return _skip(name, "geen Search Console gekoppeld")
    run = CheckRun(name=name, ok=True, covers={"gsc_niet_geindexeerd", "gsc_canonical_afwijkend"})
    prev_bad = ctx.state.get("bad::gsc_niet_geindexeerd", []) + ctx.state.get("bad::gsc_canonical_afwijkend", [])
    targets = list(dict.fromkeys(prev_bad + ctx.key_urls))[: ctx.client.inspect_limit]

    not_indexed, other_canonical, details = [], [], {}
    for url in targets:
        try:
            res = ctx.google.inspect(ctx.client.gsc_property, url)
        except Exception as exc:
            if "429" in str(exc) or "quota" in str(exc).lower():
                # quota op: gevonden problemen tellen wel, maar we verklaren vandaag niets opgelost
                run.ok = False
                run.error = "URL Inspection-quota bereikt"
                break
            raise
        verdict = res.get("verdict", "")
        if verdict and verdict != "PASS":
            not_indexed.append(url)
            details[url] = res.get("coverageState", verdict)
        g, u = res.get("googleCanonical"), res.get("userCanonical")
        if g and u and normalize(g) != normalize(u):
            other_canonical.append(url)
            details.setdefault(url, f"Google kiest {g}")

    if run.ok:
        ctx.state.set("bad::gsc_niet_geindexeerd", not_indexed)
        ctx.state.set("bad::gsc_canonical_afwijkend", other_canonical)
    if not_indexed:
        run.findings.append(Finding("gsc_niet_geindexeerd", Severity.HOOG, not_indexed, data={"details": details}))
    if other_canonical:
        run.findings.append(Finding("gsc_canonical_afwijkend", Severity.MIDDEL, other_canonical, data={"details": details}))
    return run


def check_gsc_sitemaps(ctx: Context) -> CheckRun:
    name = "gsc_sitemaps"
    if not (ctx.google and ctx.client.gsc_property):
        return _skip(name, "geen Search Console gekoppeld")
    run = CheckRun(name=name, ok=True, covers={"gsc_sitemap_fouten", "gsc_sitemap_niet_gelezen"})
    stale_days = ctx.client.threshold("sitemap_niet_gelezen_dagen", 14)
    now = datetime.now(timezone.utc)
    for sm in ctx.google.sitemaps(ctx.client.gsc_property):
        path = sm.get("path", "")
        if int(sm.get("errors", 0) or 0) > 0:
            run.findings.append(Finding("gsc_sitemap_fouten", Severity.MIDDEL, [path], scope=path, detail=f"{sm.get('errors')} fouten"))
        last = sm.get("lastDownloaded")
        if last:
            age = now - datetime.fromisoformat(last.replace("Z", "+00:00"))
            if age > timedelta(days=stale_days):
                run.findings.append(
                    Finding("gsc_sitemap_niet_gelezen", Severity.MIDDEL, [path], scope=path, detail=f"Laatst gelezen {last[:10]}")
                )
    return run


def check_tracking(ctx: Context, today: date | None = None) -> CheckRun:
    """Tracking-uitval: alleen alarm als twee dagen op rij (D-1 en D-2) ver onder het normale niveau
    van dezelfde weekdag liggen. D-1 alleen is te riskant: GA4 verwerkt soms nog na."""
    name = "ga4_tracking"
    if not (ctx.google and ctx.client.ga4_property):
        return _skip(name, "geen GA4 gekoppeld")
    run = CheckRun(name=name, ok=True, covers={"tracking_uitval"})
    today = today or date.today()
    sessions = ctx.google.daily_sessions(ctx.client.ga4_property)
    drop = ctx.client.threshold("tracking_daling_pct", 80) / 100

    def key(d: date) -> str:
        return d.strftime("%Y%m%d")

    low_days = []
    for back in (1, 2):
        day = today - timedelta(days=back)
        baseline = [sessions.get(key(day - timedelta(weeks=w)), 0) for w in range(1, 5)]
        base = mean(baseline)
        actual = sessions.get(key(day), 0)
        if base >= 20 and actual < base * (1 - drop):
            low_days.append((str(day), actual, round(base)))
    if len(low_days) == 2:
        detail = "; ".join(f"{d}: {a} sessies (normaal ~{b})" for d, a, b in low_days)
        run.findings.append(Finding("tracking_uitval", Severity.KRITIEK, [ctx.client.base_url], detail=detail))
    return run
