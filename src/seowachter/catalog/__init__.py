"""Laadt de actiekaarten en vertaalt een Finding naar een actie in klanttaal. Geen taalmodel nodig."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

from seowachter.models import Finding, Severity

_SEVERITY_BY_LABEL = {s.label.lower(): s for s in Severity}


@dataclass
class ActionCard:
    check_id: str
    titel: str
    waarom: str
    actie: str
    wie: str
    ernst: Severity
    intern: bool = False


@lru_cache(maxsize=1)
def cards() -> dict[str, ActionCard]:
    raw = yaml.safe_load((Path(__file__).parent / "acties.yml").read_text(encoding="utf-8"))
    out = {}
    for check_id, c in raw.items():
        out[check_id] = ActionCard(
            check_id=check_id,
            titel=c["titel"],
            waarom=c["waarom"],
            actie=c["actie"],
            wie=c["wie"],
            ernst=parse_severity(c["ernst"]),
            intern=bool(c.get("intern", False)),
        )
    return out


def parse_severity(label: str) -> Severity:
    try:
        return _SEVERITY_BY_LABEL[label.strip().lower()]
    except KeyError as exc:
        raise ValueError(f"Onbekende ernst: {label}") from exc


def card_for(check_id: str) -> ActionCard:
    """Onbekend type? Dan een generieke kaart die altijd via review loopt (nooit ongefilterd naar de klant)."""
    found = cards().get(check_id)
    if found:
        return found
    return ActionCard(
        check_id=check_id,
        titel=f"Nieuwe bevinding: {check_id}",
        waarom="Voor dit type bevinding is nog geen actiekaart geschreven.",
        actie="Consultant beoordeelt de bevinding en voegt een actiekaart toe aan catalog/acties.yml.",
        wie="Follo",
        ernst=Severity.MIDDEL,
        intern=True,
    )


def render(card: ActionCard, finding: Finding) -> dict[str, str]:
    fmt = {"n": len(finding.urls) or 1, "scope": finding.scope or "hele site"}
    return {
        "titel": card.titel.format(**fmt),
        "waarom": card.waarom.format(**fmt),
        "actie": card.actie.format(**fmt),
        "wie": card.wie,
    }
