"""Meldingen aan de consultant. Alleen bij iets dat aandacht vraagt; een rustige dag is een stille dag."""

from __future__ import annotations

import requests

from seowachter.config import ClientConfig
from seowachter.models import Severity
from seowachter.sync import Event

URGENT_KINDS = {"nieuw", "heropend", "intern", "review"}
LABELS = {
    "nieuw": "Nieuwe actie bij de klant",
    "heropend": "Opnieuw open",
    "nog_niet_opgelost": "Klant meldde gereed, maar nog niet opgelost",
    "intern": "Interne melding",
    "review": "Te beoordelen",
    "opgelost": "Opgelost en geverifieerd",
}


def urgent(events: list[Event]) -> list[Event]:
    return [e for e in events if e.kind == "intern" or (e.kind in URGENT_KINDS and e.severity >= Severity.HOOG)]


def build_message(cfg: ClientConfig, events: list[Event], errors: list[str]) -> str | None:
    hot = urgent(events)
    not_fixed = [e for e in events if e.kind == "nog_niet_opgelost"]
    if not hot and not not_fixed and not errors:
        return None
    sheet = f"https://docs.google.com/spreadsheets/d/{cfg.sheet_id}" if cfg.sheet_id else ""
    lines = [f"*SEO-wachter: {cfg.name}*" + (f" (<{sheet}|sheet>)" if sheet else "")]
    for e in sorted(hot + not_fixed, key=lambda e: -e.severity):
        lines.append(f"• [{e.severity.label}] {LABELS[e.kind]}: {e.title} ({e.action_id})")
    fixed = sum(1 for e in events if e.kind == "opgelost")
    if fixed:
        lines.append(f"✓ {fixed} actie(s) vandaag geverifieerd als opgelost")
    for err in errors:
        lines.append(f"⚠ Check kon niet draaien: {err}")
    return "\n".join(lines)


def send(webhook: str, text: str) -> None:
    r = requests.post(webhook, json={"text": text}, timeout=15)
    r.raise_for_status()


def send_bot(token: str, channel_id: str, text: str) -> None:
    """Eén Follo Slack-bot voor alle klanten; de wizard bewaart alleen het kanaal-ID."""
    r = requests.post(
        "https://slack.com/api/chat.postMessage",
        headers={"Authorization": f"Bearer {token}"},
        json={"channel": channel_id, "text": text, "unfurl_links": False},
        timeout=15,
    )
    r.raise_for_status()
    body = r.json()
    if not body.get("ok"):
        raise RuntimeError(f"Slack: {body.get('error')}")
