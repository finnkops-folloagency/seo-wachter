"""Draait alle checks voor één klant en synchroniseert de uitkomst met de werkplek."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from seowachter.checks import Context, safe
from seowachter.checks.google_checks import check_gsc_sitemaps, check_tracking, check_url_inspection
from seowachter.checks.pages import check_key_pages
from seowachter.checks.site import check_homepage, check_robots
from seowachter.checks.sitemaps import check_sitemap_sample, check_sitemaps
from seowachter.config import ClientConfig
from seowachter.fetch import Fetcher
from seowachter.models import CheckRun, Finding, Severity
from seowachter.sync import ACTION_COLUMNS, DETAIL_COLUMNS, REVIEW_COLUMNS, Event, apply_client_rules, reconcile

LIVE_CHECKS = [
    ("homepage", check_homepage),
    ("robots", check_robots),
    ("sitemaps", check_sitemaps),
    ("sitemap_steekproef", check_sitemap_sample),
    ("belangrijke_paginas", check_key_pages),
]
GOOGLE_CHECKS = [
    ("gsc_inspectie", check_url_inspection),
    ("gsc_sitemaps", check_gsc_sitemaps),
    ("ga4_tracking", check_tracking),
]


@dataclass
class Report:
    client: str
    runs: list[CheckRun]
    events: list[Event]
    errors: list[str] = field(default_factory=list)
    requests_made: int = 0

    def summary(self) -> str:
        ok = sum(r.ok for r in self.runs)
        found = sum(len(r.findings) for r in self.runs)
        kinds: dict[str, int] = {}
        for e in self.events:
            kinds[e.kind] = kinds.get(e.kind, 0) + 1
        return (f"{self.client}: {ok}/{len(self.runs)} checks ok, {found} bevindingen, "
                f"{self.requests_made} HTTP-verzoeken, events {kinds or 'geen'}")


def run_client(cfg: ClientConfig, workspace, state, google=None, today: date | None = None, fetcher: Fetcher | None = None) -> Report:
    today_s = str(today or date.today())
    state.set("_today", today_s)
    ctx = Context(client=cfg, fetcher=fetcher or Fetcher(cfg.user_agent_suffix), state=state, google=google)

    runs: list[CheckRun] = [safe(name, fn, ctx) for name, fn in LIVE_CHECKS]

    extra: list[Finding] = []
    if ctx.fetcher.looks_blocked:
        # we worden geweigerd: geen enkele live-bevinding is dan te vertrouwen
        for r in runs:
            r.ok, r.findings = False, []
        extra.append(Finding("bron_geblokkeerd", Severity.HOOG, [cfg.base_url],
                             detail=f"{ctx.fetcher.blocked} van {ctx.fetcher.requests_made} verzoeken geweigerd"))

    for name, fn in GOOGLE_CHECKS:
        run = safe(name, fn, ctx)
        if not run.ok and run.error and "gekoppeld" not in run.error and "quota" not in run.error.lower():
            extra.append(Finding("bron_fout", Severity.MIDDEL, [cfg.base_url], scope=name, detail=run.error.splitlines()[0]))
        runs.append(run)

    findings = apply_client_rules([f for r in runs for f in r.findings] + extra, cfg)
    covered = {c for r in runs if r.ok for c in r.covers}
    if not ctx.fetcher.looks_blocked:
        covered.add("bron_geblokkeerd")
    covered |= {"bron_fout"}

    result = reconcile(
        findings,
        covered,
        workspace.read("Acties"),
        workspace.read("Te beoordelen"),
        cfg,
        today_s,
        ignored_ids=set(state.get("ignored_ids", [])),
        id_index=state.get("id_index", {}),
    )
    workspace.write("Acties", ACTION_COLUMNS, result.actions)
    workspace.write("Te beoordelen", REVIEW_COLUMNS, result.review)
    workspace.write("Details", DETAIL_COLUMNS, result.details)
    state.set("ignored_ids", sorted(result.ignored_ids))
    state.set("id_index", result.id_index)
    state.set("last_run", today_s)
    state.save()

    errors = [f"{r.name}: {r.error.splitlines()[0]}" for r in runs
              if not r.ok and r.error and "gekoppeld" not in r.error]
    return Report(cfg.name, runs, result.events, errors, ctx.fetcher.requests_made)
