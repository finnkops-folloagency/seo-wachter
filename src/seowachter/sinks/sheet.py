"""Google Sheets als werkplek voor klant en consultant, en als geheugen tussen runs.

Klantsheet (gedeeld met de klant):
  <tabblad dat de consultant opgaf>   de acties; de klant werkt Status en Opmerking bij
  SEO-wachter details                 alle URL's per actie
Intern werkbestand (alleen Follo):
  Te beoordelen                       nieuwe acties en interne meldingen, met kolom Besluit
  _Geheugen                           wat de tool onthoudt tussen runs

Interne zaken staan bewust NIET in de klantsheet: een verborgen tabblad kan de klant gewoon zichtbaar maken.
Zonder intern werkbestand (oude YAML-configs) valt alles terug op de klantsheet.
"""

from __future__ import annotations

import json
from typing import Any

from seowachter.sync import ACTION_COLUMNS, CLIENT_STATUSES, DETAIL_COLUMNS, REVIEW_COLUMNS

MAX_CELL = 45_000
STATE_COLUMNS = ["Sleutel", "Waarde"]


def _col(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def rows_to_dicts(values: list[list[str]]) -> list[dict]:
    if not values:
        return []
    header, *rows = values
    return [{h: (r[i] if i < len(r) else "") for i, h in enumerate(header)} for r in rows if any(r)]


def _dropdown(sheet_id: int, col: int, options: list[str]) -> dict:
    return {"setDataValidation": {
        "range": {"sheetId": sheet_id, "startRowIndex": 1, "startColumnIndex": col, "endColumnIndex": col + 1},
        "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": o} for o in options]},
                 "showCustomUi": True, "strict": False}}}


class _Book:
    """Eén spreadsheet: tabbladen opzoeken op titel of gid, en aanmaken als ze ontbreken."""

    def __init__(self, google, spreadsheet_id: str):
        self.g = google
        self.id = spreadsheet_id
        meta = google.sheets_meta(spreadsheet_id)
        self.by_title = {s["properties"]["title"]: s["properties"]["sheetId"] for s in meta.get("sheets", [])}

    def title_for_gid(self, gid: str) -> str | None:
        for title, sid in self.by_title.items():
            if str(sid) == str(gid):
                return title
        return None

    def ensure(self, title: str, columns: list[str], hidden: bool = False, dropdowns: dict[str, list[str]] | None = None) -> None:
        if title in self.by_title:
            existing = self.g.sheets_get(self.id, f"'{title}'!A1:{_col(len(columns))}1")
            if not existing or not any(existing[0]):
                if self.g.sheets_get(self.id, f"'{title}'!A2:Z5"):
                    raise ValueError(f"Tabblad '{title}' bevat al gegevens; de SEO-wachter overschrijft die niet")
                self.g.sheets_put(self.id, f"'{title}'!A1", [columns])
            elif existing[0][0] != columns[0]:
                # nooit het werk van een consultant of klant overschrijven
                raise ValueError(f"Tabblad '{title}' bevat al andere gegevens; kies een leeg tabblad")
            return
        res = self.g.sheets_batch_update(self.id, [{"addSheet": {"properties": {
            "title": title, "hidden": hidden, "gridProperties": {"frozenRowCount": 1}}}}])
        sid = res["replies"][0]["addSheet"]["properties"]["sheetId"]
        self.by_title[title] = sid
        self.g.sheets_put(self.id, f"'{title}'!A1", [columns])
        fmt = [{"repeatCell": {
            "range": {"sheetId": sid, "startRowIndex": 0, "endRowIndex": 1},
            "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
            "fields": "userEnteredFormat.textFormat.bold"}}]
        for col_name, options in (dropdowns or {}).items():
            fmt.append(_dropdown(sid, columns.index(col_name), options))
        self.g.sheets_batch_update(self.id, fmt)

    def read(self, title: str, width: int = 26) -> list[dict]:
        return rows_to_dicts(self.g.sheets_get(self.id, f"'{title}'!A1:{_col(width)}"))

    def write(self, title: str, columns: list[str], rows: list) -> None:
        values = [columns] + [[r.get(c, "") for c in columns] if isinstance(r, dict) else r for r in rows]
        self.g.sheets_clear(self.id, f"'{title}'!A2:{_col(max(26, len(columns)))}")
        self.g.sheets_put(self.id, f"'{title}'!A1", values)


class SheetWorkspace:
    """Werkplek met logische tabbladen (Acties, Details, Te beoordelen, _Geheugen) verdeeld over
    de klantsheet en het interne werkbestand."""

    def __init__(self, google, sheet_id: str, tab_id: str = "", intern_sheet_id: str = ""):
        client = _Book(google, sheet_id)
        intern = _Book(google, intern_sheet_id) if intern_sheet_id else client

        actions_title = "Acties"
        if tab_id:
            found = client.title_for_gid(tab_id)
            if not found:
                raise ValueError(f"Tabblad met gid {tab_id} bestaat niet (meer) in de klantsheet")
            actions_title = found

        status_col = {"Status": CLIENT_STATUSES}
        review_col = {"Besluit (Doorzetten / Negeren)": ["Doorzetten", "Negeren"]}
        client.ensure(actions_title, ACTION_COLUMNS, dropdowns=status_col)
        client.ensure("SEO-wachter details", DETAIL_COLUMNS)
        intern.ensure("Te beoordelen", REVIEW_COLUMNS, dropdowns=review_col)
        intern.ensure("_Geheugen", STATE_COLUMNS, hidden=intern is client)

        self.tabs = {
            "Acties": (client, actions_title),
            "Details": (client, "SEO-wachter details"),
            "Te beoordelen": (intern, "Te beoordelen"),
            "_Geheugen": (intern, "_Geheugen"),
        }

    def read(self, tab: str) -> list[dict]:
        book, title = self.tabs[tab]
        return book.read(title)

    def write(self, tab: str, columns: list[str], rows: list) -> None:
        book, title = self.tabs[tab]
        book.write(title, columns, rows)


class SheetState:
    """StateStore op het tabblad _Geheugen (sleutel, JSON-waarde)."""

    def __init__(self, ws: SheetWorkspace):
        self.ws = ws
        self.data: dict[str, Any] = {}
        for row in ws.read("_Geheugen"):
            try:
                self.data[row["Sleutel"]] = json.loads(row.get("Waarde") or "null")
            except (json.JSONDecodeError, KeyError):
                continue

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        rows = []
        for k, v in sorted(self.data.items()):
            dumped = json.dumps(v, ensure_ascii=False)
            if len(dumped) > MAX_CELL:  # celgrens van Google Sheets
                continue
            rows.append([k, dumped])
        self.ws.write("_Geheugen", STATE_COLUMNS, rows)
