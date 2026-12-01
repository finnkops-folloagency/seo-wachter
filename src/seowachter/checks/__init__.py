"""Checks. Elke check is een functie (ctx) -> CheckRun en mag nooit de hele run laten crashen."""

from __future__ import annotations

import re
import traceback
from dataclasses import dataclass, field
from typing import Callable

from seowachter.config import ClientConfig
from seowachter.fetch import Fetcher
from seowachter.models import CheckRun
from seowachter.state import StateStore


@dataclass
class Context:
    client: ClientConfig
    fetcher: Fetcher
    state: StateStore
    google: object | None = None  # seowachter.google.GoogleClient wanneer credentials aanwezig zijn
    sitemap_urls: list[str] = field(default_factory=list)
    key_urls: list[str] = field(default_factory=list)
    _ignore: list[re.Pattern] | None = None

    def ignored(self, url: str) -> bool:
        if self._ignore is None:
            self._ignore = [re.compile(p) for p in self.client.ignore_url_patterns]
        return any(p.search(url) for p in self._ignore)


def safe(name: str, fn: Callable[[Context], CheckRun], ctx: Context) -> CheckRun:
    try:
        return fn(ctx)
    except Exception as exc:  # een kapotte check is een melding voor ons, geen actie voor de klant
        return CheckRun(name=name, ok=False, error=f"{type(exc).__name__}: {exc}\n{traceback.format_exc(limit=3)}")
