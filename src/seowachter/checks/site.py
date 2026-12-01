"""Homepage en robots.txt: de checks die een hele site in één klap kunnen raken."""

from __future__ import annotations

import hashlib
from urllib import robotparser
from urllib.parse import urljoin

from seowachter.checks import Context
from seowachter.models import CheckRun, Finding, Severity

AI_CRAWLERS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "PerplexityBot"]


def check_homepage(ctx: Context) -> CheckRun:
    run = CheckRun(name="homepage", ok=True, covers={"site_onbereikbaar", "homepage_noindex"})
    url = ctx.client.base_url + "/"
    page = None
    for _ in range(6):  # volg maximaal 5 redirects (http naar https, www, taal)
        page = ctx.fetcher.page(url)
        if not page.redirected:
            break
        url = page.final_url
    if page is None or page.error or page.status >= 500 or page.status == 404:
        if page is not None and page.status in (401, 403, 429):
            run.ok = False
            run.error = f"homepage gaf {page.status}: mogelijk geblokkeerd"
            return run
        status = page.error if page and page.error else page.status if page else "onbekend"
        run.findings.append(Finding("site_onbereikbaar", Severity.KRITIEK, [url], detail=f"Status: {status}"))
        return run
    if page.noindex:
        run.findings.append(Finding("homepage_noindex", Severity.KRITIEK, [url]))
    ctx.state.set("homepage_final_url", url)
    return run


def check_robots(ctx: Context) -> CheckRun:
    run = CheckRun(
        name="robots",
        ok=True,
        covers={"robots_onbereikbaar", "robots_blokkeert_alles", "robots_gewijzigd", "ai_crawlers_geblokkeerd"},
    )
    robots_url = urljoin(ctx.client.base_url + "/", "/robots.txt")
    r = ctx.fetcher.get(robots_url)
    if r is None or r.status_code >= 500:
        run.findings.append(
            Finding("robots_onbereikbaar", Severity.HOOG, [robots_url], detail=f"Status: {getattr(r, 'status_code', 'geen verbinding')}")
        )
        return run
    if r.status_code in (401, 403, 429):
        run.ok = False
        run.error = f"robots.txt gaf {r.status_code}"
        return run
    text = r.text if r.status_code == 200 else ""

    parser = robotparser.RobotFileParser()
    parser.parse(text.splitlines())
    probe = [ctx.client.base_url + "/", ctx.client.base_url + "/seo-wachter-controle-pagina"]
    if not any(parser.can_fetch("Googlebot", u) for u in probe):
        run.findings.append(Finding("robots_blokkeert_alles", Severity.KRITIEK, [robots_url]))
    else:
        blocked = [bot for bot in AI_CRAWLERS if not parser.can_fetch(bot, probe[0])]
        if blocked:
            run.findings.append(
                Finding("ai_crawlers_geblokkeerd", Severity.LAAG, [robots_url], scope=", ".join(blocked))
            )

    digest = hashlib.sha256(text.encode()).hexdigest()[:16]
    previous = ctx.state.get("robots_hash")
    if previous and previous != digest:
        ctx.state.set("robots_changed_on", ctx.state.get("_today"))
        ctx.state.set("robots_previous", ctx.state.get("robots_text", ""))
    ctx.state.set("robots_hash", digest)
    ctx.state.set("robots_text", text[:20_000])
    changed_on = ctx.state.get("robots_changed_on")
    if changed_on and changed_on == ctx.state.get("_today"):
        run.findings.append(
            Finding("robots_gewijzigd", Severity.HOOG, [robots_url], scope=changed_on, detail="Robots.txt is sinds de vorige controle aangepast.")
        )

    ctx.state.set(
        "robots_sitemaps",
        [line.split(":", 1)[1].strip() for line in text.splitlines() if line.lower().startswith("sitemap:")],
    )
    return run
