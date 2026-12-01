"""Lokale werkplek voor testen en proefdraaien: dezelfde tabbladen als CSV-bestanden."""

from __future__ import annotations

import csv
from pathlib import Path


class LocalWorkspace:
    def __init__(self, directory: str | Path):
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, tab: str) -> Path:
        return self.dir / f"{tab.replace(' ', '_')}.csv"

    def read(self, tab: str) -> list[dict]:
        p = self._path(tab)
        if not p.exists():
            return []
        with p.open(encoding="utf-8", newline="") as fh:
            return list(csv.DictReader(fh))

    def write(self, tab: str, columns: list[str], rows: list) -> None:
        with self._path(tab).open("w", encoding="utf-8", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(columns)
            for r in rows:
                w.writerow([r.get(c, "") for c in columns] if isinstance(r, dict) else r)
