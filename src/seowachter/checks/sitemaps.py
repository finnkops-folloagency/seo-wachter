"""XML-sitemaps: bereikbaarheid, geldigheid, plotselinge dalingen en een roterende steekproef van URL's.

De steekproef roteert per dag, zodat bij grote sites in een paar weken alles langskomt.
URL's die eerder fout waren, worden ALTIJD opnieuw gecontroleerd. Alleen zo kan de tool
betrouwbaar zeggen dat een probleem echt is opgelost.
"""

from __future__ import annotations

import gzip
import xml.etree.ElementTree as ET
from urllib.parse import urljoin

from seowachter.checks import Context
from seowachter.fetch import normalize
from seowachter.models import CheckRun, Finding, Severity

MAX_CHILD_SITEMAPS = 60
SAMPLED_CHECKS = ("sitemap_niet_200", "sitemap_noindex", "sitemap_canonical_elders")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _parse(content: bytes) -> ET.Element:
    if content[:2] == b"\x1f\x8b":
        content = gzip.decompress(content)
    return ET.fromstring(content)


def discover(ctx: Context) -> list[str]:
    if ctx.client.sitemaps:
        return [urljoin(ctx.client.base_url + "/", s) for s in ctx.client.sitemaps]
    from_robots = ctx.state.get("robots_sitemaps") or []
    return from_robots or [ctx.client.base_url + "/sitemap.xml"]


def check_sitemaps(ctx: Context) -> CheckRun:
    run = CheckRun(name="sitemaps", ok=True, covers={"sitemap_onbereikbaar", "sitemap_ongeldig", "sitemap_daling"})
    drop_pct = ctx.client.threshold("sitemap_daling_pct", 30)
    all_urls: list[str] = []

    for top in discover(ctx):
        queue, seen, urls, broken = [top], set(), [], False
        while queue and len(seen) < MAX_CHILD_SITEMAPS:
            sm = queue.pop(0)
            if sm in seen:
                continue
            seen.add(sm)
            r = ctx.fetcher.get(sm)
            if r is None or r.status_code != 200:
                if r is not None and r.status_code in (401, 403, 429):
                    run.ok = False
                    run.error = f"{sm} gaf {r.status_code}"
                    return run
                status = getattr(r, "status_code", "geen verbinding")
                run.findings.append(Finding("sitemap_onbereikbaar", Severity.HOOG, [sm], scope=sm, detail=f"Status: {status}"))
                broken = True
                continue
            try:
                root = _parse(r.content)
            except (ET.ParseError, OSError) as exc:
                run.findings.append(Finding("sitemap_ongeldig", Severity.HOOG, [sm], scope=sm, detail=str(exc)[:200]))
                broken = True
                continue
            for el in root:
                loc = next((c.text.strip() for c in el if _local(c.tag) == "loc" and c.text), None)
                if not loc:
                    continue
                (queue if _local(root.tag) == "sitemapindex" else urls).append(loc)

        if not broken:
            key = f"sitemap_count::{top}"
            previous = ctx.state.get(key)
            if previous and len(urls) < previous * (1 - drop_pct / 100):
                run.findings.append(
                    Finding(
                        "sitemap_daling",
                        Severity.HOOG,
                        [top],
                        scope=top,
                        detail=f"Van {previous} naar {len(urls)} URL's",
                        data={"voor": previous, "na": len(urls)},
                    )
                )
            else:
                ctx.state.set(key, len(urls))  # alleen bijwerken als er geen daling is: de daling blijft zo zichtbaar tot hersteld
        all_urls.extend(urls)

    ctx.sitemap_urls = list(dict.fromkeys(all_urls))
    return run


def check_sitemap_sample(ctx: Context) -> CheckRun:
    run = CheckRun(name="sitemap_steekproef", ok=True, covers=set(SAMPLED_CHECKS))
    pool = [u for u in ctx.sitemap_urls if not ctx.ignored(u)]
    if not pool:
        # geen sitemap-URL's: dat is al gemeld door check_sitemaps; stil overslaan, niets afsluiten
        run.ok = bool(ctx.sitemap_urls)
        return run

    previously_bad: list[str] = []
    for cid in SAMPLED_CHECKS:
        previously_bad += ctx.state.get(f"bad::{cid}", [])
    previously_bad = [u for u in dict.fromkeys(previously_bad) if u in set(pool)]

    size = ctx.client.sitemap_sample
    offset = ctx.state.get("sample_offset", 0) % len(pool)
    rotating = (pool[offset:] + pool[:offset])[:size]
    ctx.state.set("sample_offset", offset + size)
    sample = list(dict.fromkeys(previously_bad + rotating))

    bad: dict[str, list[str]] = {cid: [] for cid in SAMPLED_CHECKS}
    for url in sample:
        p = ctx.fetcher.page(url)
        if p.status in (401, 403, 429):
            continue
        if not p.ok:
            bad["sitemap_niet_200"].append(url)
        elif p.noindex:
            bad["sitemap_noindex"].append(url)
        elif p.canonical and normalize(p.canonical) != normalize(url):
            bad["sitemap_canonical_elders"].append(url)

    for cid, urls in bad.items():
        ctx.state.set(f"bad::{cid}", urls)
        if urls:
            sev = Severity.MIDDEL if cid != "sitemap_canonical_elders" else Severity.LAAG
            run.findings.append(Finding(cid, sev, urls, detail=f"In steekproef van {len(sample)} URL's"))
    return run
