"""Klantconfiguratie. Eén YAML-bestand per klant in clients/.

Geheimen (service account, Slack-webhooks) staan NOOIT in deze bestanden; de config
verwijst alleen naar de naam van een omgevingsvariabele (GitHub Secret).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

MODES = {"review", "auto"}


@dataclass
class ClientConfig:
    slug: str
    name: str
    site: str
    consultant: str = ""
    consultant_email: str = ""
    sheet_id: str = ""
    sheet_tab_id: str = ""        # gid van het tabblad dat de consultant opgaf; leeg = tabblad "Acties"
    intern_sheet_id: str = ""     # intern werkbestand (Te beoordelen + geheugen); leeg = in de klantsheet
    slack_channel_id: str = ""    # kanaal voor de Follo Slack-bot
    mode: str = "review"
    auto_publish: list[str] = field(default_factory=list)
    gsc_property: str = ""
    ga4_property: str = ""
    sitemaps: list[str] = field(default_factory=list)
    key_pages: list[str] = field(default_factory=list)
    top_pages_from_gsc: int = 50
    inspect_limit: int = 100
    sitemap_sample: int = 200
    slack_webhook_env: str = ""
    ignore_checks: list[str] = field(default_factory=list)
    ignore_url_patterns: list[str] = field(default_factory=list)
    severity_overrides: dict[str, str] = field(default_factory=dict)
    thresholds: dict[str, float] = field(default_factory=dict)
    user_agent_suffix: str = ""

    @property
    def base_url(self) -> str:
        return self.site.rstrip("/")

    @property
    def slack_webhook(self) -> str:
        return os.environ.get(self.slack_webhook_env, "") if self.slack_webhook_env else ""

    def threshold(self, key: str, default: float) -> float:
        return float(self.thresholds.get(key, default))


def load_client(path: str | Path) -> ClientConfig:
    path = Path(path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    raw.setdefault("slug", path.stem)
    unknown = set(raw) - set(ClientConfig.__dataclass_fields__)
    if unknown:
        raise ValueError(f"{path.name}: onbekende velden {sorted(unknown)}")
    for required in ("name", "site"):
        if not raw.get(required):
            raise ValueError(f"{path.name}: verplicht veld '{required}' ontbreekt")
    cfg = ClientConfig(**raw)
    if cfg.mode not in MODES:
        raise ValueError(f"{path.name}: mode moet een van {sorted(MODES)} zijn")
    if not cfg.site.startswith(("http://", "https://")):
        raise ValueError(f"{path.name}: site moet beginnen met https://")
    return cfg


def load_all(directory: str | Path = "clients") -> list[ClientConfig]:
    return [
        load_client(p)
        for p in sorted(Path(directory).glob("*.yml"))
        if not p.name.startswith("_")
    ]
