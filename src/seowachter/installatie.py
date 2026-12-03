"""Installatie-instellingen uit installatie.yml in de root van de repo.

Omgevingsvariabelen gaan voor (handig voor lokaal testen), maar zijn nooit nodig:
niemand hoeft in GitHub secrets of variables in te stellen.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

FILE = Path(os.environ.get("SEOWACHTER_INSTALLATIE", "installatie.yml"))
KEYS = ("register_sheet_id", "service_account_email", "workload_identity_provider", "beheer_sheet_id")


@lru_cache(maxsize=1)
def load() -> dict[str, str]:
    data = yaml.safe_load(FILE.read_text(encoding="utf-8")) if FILE.exists() else {}
    data = data or {}
    out = {k: str(data.get(k) or "").strip() for k in KEYS}
    if os.environ.get("REGISTER_SHEET_ID", "").strip():
        out["register_sheet_id"] = os.environ["REGISTER_SHEET_ID"].strip()
    return out


def missing() -> list[str]:
    """Wat er nog ontbreekt voordat de wachter in GitHub kan draaien."""
    cfg = load()
    out = []
    if not cfg["register_sheet_id"]:
        out.append("register_sheet_id")
    keyless = cfg["workload_identity_provider"] and cfg["service_account_email"]
    if not keyless and not os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip():
        out.append("service_account_email + workload_identity_provider (draai setup/installeer.sh)")
    return out
