"""Belangrijke pagina's: vaste lijst uit de config plus de toppagina's uit Search Console.

Dit zijn de pagina's waar het geld zit, dus die controleren we elke dag volledig.
"""

from __future__ import annotations

from urllib.parse import urljoin

from seowachter.checks import Context
from seowachter.fetch import normalize
from seowachter.models import CheckRun, Finding, Severity

PAGE_CHECKS = {
    "pagina_fout": Severity.KRITIEK,
    "pagina_redirect": Severity.MIDDEL,
    "pagina_noindex": Severity.KRITIEK,
    "pagina_canonical_elders": Severity.HOOG,
    "pagina_canonical_gewijzigd": Severity.MIDDEL,
    "pagina_title_ontbreekt": Severity.MIDDEL,
    "pagina_traag": Severity.LAAG,
}


def collect_key_urls(ctx: Context) -> list[str]:
    urls = [urljoin(ctx.client.base_url + "/", p) for p in ctx.client.key_pages]
    if ctx.google and ctx.client.gsc_property and ctx.client.top_pages_from_gsc:
        urls += ctx.google.top_pages(ctx.client.gsc_property, ctx.client.top_pages_from_gsc)
    return [u for u in dict.fromkeys(urls) if not ctx.ignored(u)]


def check_key_pages(ctx: Context) -> CheckRun:
    run = CheckRun(name="belangrijke_paginas", ok=True, covers=set(PAGE_CHECKS))
    if not ctx.key_urls:
        ctx.key_urls = collect_key_urls(ctx)
    slow_ms = ctx.client.threshold("traag_ms", 3000)
    canonicals: dict = ctx.state.get("canonicals", {})
    bad: dict[str, list[str]] = {cid: [] for cid in PAGE_CHECKS}
    details: dict[str, dict] = {cid: {} for cid in PAGE_CHECKS}

    for url in ctx.key_urls:
        p = ctx.fetcher.page(url)
        if p.status in (401, 403, 429):
            continue
        if p.error or p.status >= 400:
            bad["pagina_fout"].append(url)
            details["pagina_fout"][url] = p.error or str(p.status)
            continue
        if p.redirected:
            # de homepage die naar / of https doorverwijst is normaal; die is al door check_homepage gedekt
            if normalize(p.final_url) != normalize(url) and normalize(url) != normalize(ctx.client.base_url):
                bad["pagina_redirect"].append(url)
                details["pagina_redirect"][url] = p.final_url
            continue
        if p.noindex:
            bad["pagina_noindex"].append(url)
        if p.canonical and normalize(p.canonical) != normalize(url):
            bad["pagina_canonical_elders"].append(url)
            details["pagina_canonical_elders"][url] = p.canonical
        prev = canonicals.get(url)
        if prev is not None and prev != p.canonical:
            bad["pagina_canonical_gewijzigd"].append(url)
            details["pagina_canonical_gewijzigd"][url] = f"{prev or '(geen)'} -> {p.canonical or '(geen)'}"
        canonicals[url] = p.canonical
        if not p.title:
            bad["pagina_title_ontbreekt"].append(url)
        if p.elapsed_ms > slow_ms:
            bad["pagina_traag"].append(url)
            details["pagina_traag"][url] = f"{p.elapsed_ms} ms"

    ctx.state.set("canonicals", canonicals)
    for cid, urls in bad.items():
        if urls:
            run.findings.append(Finding(cid, PAGE_CHECKS[cid], urls, data={"details": details[cid]}))
    return run
