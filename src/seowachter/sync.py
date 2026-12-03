"""Het hart van de tool: bevindingen van vandaag samenvoegen met wat er al in de sheet staat.

Regels:
- Eén rij per probleem (vaste ID), nooit een nieuwe rij per dag.
- Een probleem dat vandaag niet meer gevonden wordt, gaat alleen naar "Opgelost (geverifieerd)"
  als de check die het controleert vandaag betrouwbaar heeft gedraaid.
- "Gereed voor controle" van de klant wordt door de tool geverifieerd: opgelost of "Nog niet opgelost".
- "Geaccepteerd (geen actie)" van de consultant wordt nooit meer aangeraakt.
- Nieuwe acties gaan eerst naar "Te beoordelen", tenzij de klant op auto staat voor dat type.
- Interne bevindingen (catalog: intern) komen nooit in het klanttabblad.

Deze module doet geen IO, zodat de logica volledig te testen is.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from seowachter.catalog import card_for, parse_severity, render
from seowachter.config import ClientConfig
from seowachter.models import Finding, Severity

ACTION_COLUMNS = [
    "ID", "Prioriteit", "Actie", "Waarom", "Wat te doen", "Wie",
    "Aantal URL's", "Voorbeeld-URL's", "Eerst gezien", "Laatst gecontroleerd", "Status", "Opmerking",
]
REVIEW_COLUMNS = ACTION_COLUMNS[:-2] + ["Soort", "Besluit (Doorzetten / Negeren)"]
DETAIL_COLUMNS = ["ID", "Actie", "URL", "Toelichting"]

ST_NEW = "Nieuw"
ST_OPEN = "Open"
ST_REOPENED = "Opnieuw open"
ST_NOT_FIXED = "Nog niet opgelost"
ST_FIXED = "Opgelost (geverifieerd)"
ST_CLIENT_READY = "Gereed voor controle"
ST_CLIENT_BUSY = "In behandeling"
ST_ACCEPTED = "Geaccepteerd (geen actie)"
CLIENT_STATUSES = [ST_NEW, ST_OPEN, ST_CLIENT_BUSY, ST_CLIENT_READY, ST_NOT_FIXED, ST_REOPENED, ST_FIXED, ST_ACCEPTED]

MAX_EXAMPLES = 3


@dataclass
class Event:
    kind: str  # nieuw | heropend | nog_niet_opgelost | opgelost | intern | review
    severity: Severity
    action_id: str
    title: str


@dataclass
class SyncResult:
    actions: list[dict]
    review: list[dict]
    details: list[list[str]]
    events: list[Event] = field(default_factory=list)
    ignored_ids: set[str] = field(default_factory=set)
    id_index: dict[str, str] = field(default_factory=dict)


def apply_client_rules(findings: list[Finding], cfg: ClientConfig) -> list[Finding]:
    out = []
    for f in findings:
        if f.check_id in cfg.ignore_checks:
            continue
        if f.check_id in cfg.severity_overrides:
            f.severity = parse_severity(cfg.severity_overrides[f.check_id])
        out.append(f)
    return out


def _sort_key(row: dict) -> tuple:
    order = {s.label: int(s) for s in Severity}
    done = row.get("Status") in (ST_FIXED, ST_ACCEPTED)
    return (done, -order.get(row.get("Prioriteit", ""), 0), row.get("Eerst gezien", ""))


def _row_for(f: Finding, today: str) -> dict:
    card = card_for(f.check_id)
    text = render(card, f)
    return {
        "ID": f"SW-{f.fingerprint}",
        "Prioriteit": f.severity.label,
        "Actie": text["titel"],
        "Waarom": text["waarom"],
        "Wat te doen": text["actie"],
        "Wie": text["wie"],
        "Aantal URL's": str(len(f.urls)),
        "Voorbeeld-URL's": "\n".join(f.urls[:MAX_EXAMPLES]),
        "Eerst gezien": today,
        "Laatst gecontroleerd": today,
        "Status": ST_NEW,
        "Opmerking": "",
    }


def reconcile(
    findings: list[Finding],
    covered: set[str],
    actions: list[dict],
    review: list[dict],
    cfg: ClientConfig,
    today: str,
    ignored_ids: set[str] | None = None,
    id_index: dict[str, str] | None = None,
) -> SyncResult:
    """id_index koppelt een actie-ID aan zijn check_id (bewaard in het geheugen-tabblad),
    zodat we weten welke check een bestaande rij kan verifiëren."""
    ignored_ids = set(ignored_ids or ())
    id_index = dict(id_index or {})
    events: list[Event] = []
    by_id_actions = {r["ID"]: dict(r) for r in actions if r.get("ID")}
    by_id_review = {r["ID"]: dict(r) for r in review if r.get("ID")}

    # 1. Besluiten van de consultant in "Te beoordelen" verwerken
    for rid, row in list(by_id_review.items()):
        besluit = row.get("Besluit (Doorzetten / Negeren)", "").strip().lower()
        if besluit.startswith("door") and row.get("Soort") != "Intern":
            moved = {c: row.get(c, "") for c in ACTION_COLUMNS}
            moved["Status"] = ST_NEW
            by_id_actions.setdefault(rid, moved)
            del by_id_review[rid]
        elif besluit.startswith("neg"):
            ignored_ids.add(rid)
            del by_id_review[rid]

    found_ids: set[str] = set()
    details: list[list[str]] = []

    # 2. Bevindingen van vandaag verwerken
    for f in findings:
        card = card_for(f.check_id)
        fresh = _row_for(f, today)
        rid = fresh["ID"]
        found_ids.add(rid)
        id_index[rid] = f.check_id
        if rid in ignored_ids:
            continue
        for url in f.urls:
            note = (f.data.get("details") or {}).get(url, f.detail)
            details.append([rid, fresh["Actie"], url, str(note or "")])

        live = ("Prioriteit", "Actie", "Waarom", "Wat te doen", "Wie", "Aantal URL's", "Voorbeeld-URL's", "Laatst gecontroleerd")

        if rid in by_id_actions:
            row = by_id_actions[rid]
            for c in live:
                row[c] = fresh[c]
            status = row.get("Status", "")
            if status == ST_FIXED:
                row["Status"] = ST_REOPENED
                events.append(Event("heropend", f.severity, rid, fresh["Actie"]))
            elif status == ST_CLIENT_READY:
                row["Status"] = ST_NOT_FIXED
                events.append(Event("nog_niet_opgelost", f.severity, rid, fresh["Actie"]))
            elif status == ST_NEW and row.get("Eerst gezien") != today:
                row["Status"] = ST_OPEN
            continue

        if rid in by_id_review:
            row = by_id_review[rid]
            for c in live:
                row[c] = fresh[c]
            continue

        direct = (not card.intern) and cfg.mode == "auto" and f.check_id in cfg.auto_publish
        if direct:
            by_id_actions[rid] = fresh
            events.append(Event("nieuw", f.severity, rid, fresh["Actie"]))
        else:
            rrow = {c: fresh.get(c, "") for c in REVIEW_COLUMNS}
            rrow["Soort"] = "Intern" if card.intern else "Klantactie"
            rrow["Besluit (Doorzetten / Negeren)"] = ""
            by_id_review[rid] = rrow
            events.append(Event("intern" if card.intern else "review", f.severity, rid, fresh["Actie"]))

    # 3. Niet meer gevonden: alleen verifiëren als de check vandaag betrouwbaar heeft gedraaid
    def is_covered(row: dict, rid: str) -> bool:
        return id_index.get(rid) in covered

    for rid, row in by_id_actions.items():
        if rid in found_ids or row.get("Status") in (ST_FIXED, ST_ACCEPTED):
            continue
        if is_covered(row, rid):
            row["Status"] = ST_FIXED
            row["Laatst gecontroleerd"] = today
            events.append(Event("opgelost", parse_severity(row.get("Prioriteit") or "Info"), rid, row.get("Actie", "")))

    for rid in [r for r, row in by_id_review.items() if r not in found_ids and is_covered(row, r)]:
        del by_id_review[rid]

    return SyncResult(
        actions=sorted(by_id_actions.values(), key=_sort_key),
        review=sorted(by_id_review.values(), key=_sort_key),
        # Alleen URL's van acties die echt bij de klant staan; review- en interne bevindingen
        # horen niet in de klantsheet (de URL's staan in "Te beoordelen" als voorbeeld).
        details=[d for d in details if d[0] in by_id_actions],
        events=events,
        ignored_ids=ignored_ids,
        id_index=id_index,
    )
