"""Kernmodellen: een Finding is wat een check vindt, een CheckRun is de uitkomst van één check.

Belangrijk ontwerpprincipe: een check die niet betrouwbaar kon draaien (bron onbereikbaar,
quota op, crawler geblokkeerd) levert GEEN lege lijst op maar een CheckRun met ok=False.
Alleen zo kan de synchronisatie het verschil zien tussen "probleem opgelost" en
"we konden het vandaag niet controleren".
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from enum import IntEnum


class Severity(IntEnum):
    INFO = 1
    LAAG = 2
    MIDDEL = 3
    HOOG = 4
    KRITIEK = 5

    @property
    def label(self) -> str:
        return {1: "Info", 2: "Laag", 3: "Middel", 4: "Hoog", 5: "Kritiek"}[int(self)]


@dataclass
class Finding:
    """Eén probleemtype bij één klant. URL's worden gebundeld: één actie per type, niet per URL.

    `scope` maakt een finding uniek binnen hetzelfde type, bijvoorbeeld een specifieke
    sitemap of een paginatype. Leeg betekent: één actie voor de hele site.
    """

    check_id: str
    severity: Severity
    urls: list[str] = field(default_factory=list)
    scope: str = ""
    detail: str = ""
    data: dict = field(default_factory=dict)

    @property
    def fingerprint(self) -> str:
        raw = f"{self.check_id}|{self.scope}".encode()
        return hashlib.sha1(raw).hexdigest()[:8].upper()


@dataclass
class CheckRun:
    """Resultaat van één check. `covers` noemt de check_ids die deze run betrouwbaar heeft gecontroleerd."""

    name: str
    ok: bool
    covers: set[str] = field(default_factory=set)
    findings: list[Finding] = field(default_factory=list)
    error: str = ""
