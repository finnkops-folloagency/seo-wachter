"""Geheugen tussen runs (robots.txt-hash, aantallen in sitemaps, canonicals).

Nodig om veranderingen te zien in plaats van momentopnames. Lokaal is dit een JSON-bestand;
in productie een verborgen tabblad in de sheet van de klant, zodat er geen database nodig is.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Protocol


class StateStore(Protocol):
    def get(self, key: str, default: Any = None) -> Any: ...
    def set(self, key: str, value: Any) -> None: ...
    def save(self) -> None: ...


class JsonState:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.data: dict[str, Any] = {}
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
