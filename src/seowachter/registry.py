"""Het Klantenregister: één Google Sheet van Follo waarin de onboarding-wizard per klant een rij zet.

Consultants openen dit bestand nooit; de wizard schrijft erin en de motor leest het.
De motor schrijft per klant de koppelstatus terug, zodat de wizard kan tonen wat er nog mist.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from seowachter.config import ClientConfig

TAB = "Klanten"
COLUMNS = [
    "ID", "Klant", "Website", "Consultant", "Consultant e-mail", "Search Console", "GA4 property",
    "Klantsheet ID", "Klanttab ID", "Klanttab", "Intern werkbestand ID", "Slack-kanaal", "Slack-kanaal ID",
    "Modus", "Direct naar klant", "Negeer checks", "Uitsluiten", "Vaste pagina's", "Actief", "Aangemaakt",
    "Koppeling Search Console", "Koppeling GA4", "Koppeling klantsheet", "Koppeling website",
    "Laatste koppelcheck", "Laatste controle", "Open acties", "Te beoordelen",
]
STATUS_COLUMNS = COLUMNS[COLUMNS.index("Koppeling Search Console"):]


def col_letter(idx0: int) -> str:
    n, s = idx0 + 1, ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def _list(cell: str) -> list[str]:
    return [p.strip() for p in re.split(r"[,\n]", cell or "") if p.strip()]


@dataclass
class RegistryRow:
    row_number: int  # 1-based rijnummer in de sheet
    values: dict[str, str]

    @property
    def active(self) -> bool:
        return (self.values.get("Actief") or "").strip().lower() in ("ja", "yes", "true", "1")

    def to_config(self) -> ClientConfig:
        v = self.values
        site = (v.get("Website") or "").strip()
        if site and not site.startswith(("http://", "https://")):
            site = "https://" + site
        return ClientConfig(
            slug=v.get("ID") or f"rij-{self.row_number}",
            name=v.get("Klant") or site,
            site=site,
            consultant=v.get("Consultant", ""),
            consultant_email=v.get("Consultant e-mail", ""),
            sheet_id=v.get("Klantsheet ID", ""),
            sheet_tab_id=v.get("Klanttab ID", ""),
            intern_sheet_id=v.get("Intern werkbestand ID", ""),
            slack_channel_id=v.get("Slack-kanaal ID", ""),
            mode=(v.get("Modus") or "review").strip().lower(),
            auto_publish=_list(v.get("Direct naar klant", "")),
            gsc_property=v.get("Search Console", ""),
            ga4_property=(v.get("GA4 property") or "").replace("properties/", ""),
            ignore_checks=_list(v.get("Negeer checks", "")),
            ignore_url_patterns=_list(v.get("Uitsluiten", "")),
            key_pages=_list(v.get("Vaste pagina's", "")) or ["/"],
        )


class Registry:
    def __init__(self, google, sheet_id: str):
        self.g = google
        self.id = sheet_id

    def rows(self) -> list[RegistryRow]:
        values = self.g.sheets_get(self.id, f"'{TAB}'!A1:{col_letter(len(COLUMNS) - 1)}")
        if not values:
            return []
        header = values[0]
        out = []
        for i, raw in enumerate(values[1:], start=2):
            if not any(raw):
                continue
            out.append(RegistryRow(i, {h: (raw[j] if j < len(raw) else "") for j, h in enumerate(header)}))
        return out

    def settings(self) -> dict[str, str]:
        rows = self.g.sheets_get(self.id, "'Instellingen'!A2:B50")
        return {r[0]: (r[1] if len(r) > 1 else "") for r in rows if r}

    def write_status(self, row: RegistryRow, updates: dict[str, str]) -> None:
        """Schrijft alleen de statuskolommen van één rij. Zoekt de rij opnieuw op ID op,
        zodat sorteren of verwijderen in de tussentijd geen verkeerde rij overschrijft."""
        current = {r.values.get("ID"): r for r in self.rows()}
        target = current.get(row.values.get("ID"))
        if target is None:
            return
        first = COLUMNS.index(STATUS_COLUMNS[0])
        merged = [updates.get(c, target.values.get(c, "")) for c in STATUS_COLUMNS]
        rng = f"'{TAB}'!{col_letter(first)}{target.row_number}:{col_letter(len(COLUMNS) - 1)}{target.row_number}"
        self.g.sheets_put(self.id, rng, [merged])
