"""Koppelcheck: controleert per klant in het register of alle toegang klopt en schrijft dat terug.

Draait elk uur. Zo ziet een consultant binnen het uur in de wizard wat er nog mist,
in gewone taal, zonder dat iemand logbestanden hoeft te lezen.
"""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from seowachter.fetch import Fetcher
from seowachter.registry import Registry, RegistryRow
from seowachter.sinks.sheet import SheetWorkspace

OK = "OK"


def _short(exc: Exception) -> str:
    text = str(exc)
    if "403" in text or "permission" in text.lower() or "forbidden" in text.lower():
        return "Geen toegang"
    if "404" in text or "not found" in text.lower():
        return "Niet gevonden"
    return text.splitlines()[0][:120]


def check_row(google, row: RegistryRow, sa_email: str, fetcher: Fetcher | None = None) -> dict[str, str]:
    cfg = row.to_config()
    who = sa_email or "het service account"
    out: dict[str, str] = {}

    if cfg.gsc_property:
        try:
            google.sitemaps(cfg.gsc_property)
            out["Koppeling Search Console"] = OK
        except Exception as exc:
            reason = _short(exc)
            out["Koppeling Search Console"] = (
                f"Voeg {who} toe als gebruiker (Beperkt)" if reason in ("Geen toegang", "Niet gevonden") else reason
            )
    else:
        out["Koppeling Search Console"] = "Niet ingesteld"

    if cfg.ga4_property:
        try:
            google.daily_sessions(cfg.ga4_property, days=2)
            out["Koppeling GA4"] = OK
        except Exception as exc:
            reason = _short(exc)
            out["Koppeling GA4"] = f"Voeg {who} toe als Viewer" if reason in ("Geen toegang", "Niet gevonden") else reason
    else:
        out["Koppeling GA4"] = "Niet ingesteld"

    try:
        meta = google.sheets_meta(cfg.sheet_id)
        gids = {str(s["properties"]["sheetId"]) for s in meta.get("sheets", [])}
        if cfg.sheet_tab_id and cfg.sheet_tab_id not in gids:
            out["Koppeling klantsheet"] = "Tabblad bestaat niet meer"
        else:
            out["Koppeling klantsheet"] = OK
        if cfg.intern_sheet_id:
            google.sheets_meta(cfg.intern_sheet_id)
    except Exception as exc:
        reason = _short(exc)
        out["Koppeling klantsheet"] = f"Deel de sheet met {who} (Bewerker)" if reason in ("Geen toegang", "Niet gevonden") else reason
    if out.get("Koppeling klantsheet") == OK:
        # Lezen is niet genoeg: test ook schrijven door de tabbladen klaar te zetten.
        # Zo ziet de consultant direct na de onboarding de kolommen in de klantsheet staan.
        try:
            SheetWorkspace(google, cfg.sheet_id, cfg.sheet_tab_id, cfg.intern_sheet_id)
        except ValueError as exc:
            out["Koppeling klantsheet"] = str(exc)
        except Exception as exc:
            reason = _short(exc)
            out["Koppeling klantsheet"] = (
                f"{who} kan lezen maar niet schrijven: deel klantsheet en intern werkbestand als Bewerker"
                if reason in ("Geen toegang", "Niet gevonden") else reason
            )

    f = fetcher or Fetcher(cfg.user_agent_suffix)
    page = f.page(cfg.base_url + "/")
    hops = 0
    while page.redirected and hops < 5:
        page = f.page(page.final_url)
        hops += 1
    if page.status in (401, 403, 429):
        out["Koppeling website"] = "Geblokkeerd: vraag de klant FolloSEOWachter te whitelisten"
    elif page.error or page.status >= 400:
        out["Koppeling website"] = f"Niet bereikbaar ({page.error or page.status})"
    else:
        out["Koppeling website"] = OK

    out["Laatste koppelcheck"] = datetime.now(ZoneInfo("Europe/Amsterdam")).strftime("%Y-%m-%d %H:%M")
    return out


def run(google, register_id: str, only_new: bool = True) -> int:
    reg = Registry(google, register_id)
    sa_email = reg.settings().get("service_account_email", "")
    checked = 0
    for row in reg.rows():
        if not row.active:
            continue
        all_ok = all(row.values.get(c) == OK for c in
                     ("Koppeling Search Console", "Koppeling GA4", "Koppeling klantsheet", "Koppeling website"))
        if only_new and all_ok:
            continue
        reg.write_status(row, check_row(google, row, sa_email))
        checked += 1
    return checked
