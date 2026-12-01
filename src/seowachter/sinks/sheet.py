"""Google Sheet als werkplek voor klant en consultant, en als geheugen tussen runs.

Tabbladen:
  Acties          voor de klant: één rij per actie, de klant werkt Status en Opmerking bij
  Te beoordelen   voor de consultant: nieuwe acties en interne meldingen, met kolom Besluit
  Details         alle URL's per actie
  _Geheugen       verborgen: wat de tool moet onthouden tussen runs
"""

from __future__ import annotations

import json
from typing import Any

from seowachter.google import GoogleClient
from seowachter.sync import ACTION_COLUMNS, CLIENT_STATUSES, DETAIL_COLUMNS, REVIEW_COLUMNS

TAB_ACTIONS = "Acties"
TAB_REVIEW = "Te beoordelen"
TAB_DETAILS = "Details"
TAB_STATE = "_Geheugen"
MAX_CELL = 45_000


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


class SheetWorkspace:
    def __init__(self, google: GoogleClient, sheet_id: str):
        self.g = google
        self.id = sheet_id
        self._ensure_tabs()

    def _ensure_tabs(self) -> None:
        meta = self.g.sheets_meta(self.id)
        existing = {s["properties"]["title"]: s["properties"]["sheetId"] for s in meta.get("sheets", [])}
        specs = [(TAB_ACTIONS, ACTION_COLUMNS, False), (TAB_REVIEW, REVIEW_COLUMNS, False),
                 (TAB_DETAILS, DETAIL_COLUMNS, False), (TAB_STATE, ["Sleutel", "Waarde"], True)]
        for title, cols, hidden in specs:
            if title in existing:
                continue
            res = self.g.sheets_batch_update(self.id, [{"addSheet": {"properties": {
                "title": title, "hidden": hidden, "gridProperties": {"frozenRowCount": 1}}}}])
            sheet_id = res["replies"][0]["addSheet"]["properties"]["sheetId"]
            self.g.sheets_put(self.id, f"'{title}'!A1", [cols])
            fmt = [{"repeatCell": {
                "range": {"sheetId": sheet_id, "startRowIndex": 0, "endRowIndex": 1},
                "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
                "fields": "userEnteredFormat.textFormat.bold"}}]
            if title == TAB_ACTIONS:
                status_col = ACTION_COLUMNS.index("Status")
                fmt.append({"setDataValidation": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 1, "startColumnIndex": status_col, "endColumnIndex": status_col + 1},
                    "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": s} for s in CLIENT_STATUSES]},
                             "showCustomUi": True, "strict": False}}})
            if title == TAB_REVIEW:
                col = REVIEW_COLUMNS.index("Besluit (Doorzetten / Negeren)")
                fmt.append({"setDataValidation": {
                    "range": {"sheetId": sheet_id, "startRowIndex": 1, "startColumnIndex": col, "endColumnIndex": col + 1},
                    "rule": {"condition": {"type": "ONE_OF_LIST", "values": [{"userEnteredValue": "Doorzetten"}, {"userEnteredValue": "Negeren"}]},
                             "showCustomUi": True, "strict": False}}})
            self.g.sheets_batch_update(self.id, fmt)

    def read(self, tab: str) -> list[dict]:
        return rows_to_dicts(self.g.sheets_get(self.id, f"'{tab}'!A1:{_col(26)}"))

    def write(self, tab: str, columns: list[str], rows: list) -> None:
        values = [columns] + [[r.get(c, "") for c in columns] if isinstance(r, dict) else r for r in rows]
        self.g.sheets_clear(self.id, f"'{tab}'!A2:{_col(26)}")
        self.g.sheets_put(self.id, f"'{tab}'!A1", values)


class SheetState:
    """StateStore op het verborgen tabblad _Geheugen (sleutel, JSON-waarde)."""

    def __init__(self, ws: SheetWorkspace):
        self.ws = ws
        self.data: dict[str, Any] = {}
        for row in ws.read(TAB_STATE):
            try:
                self.data[row["Sleutel"]] = json.loads(row.get("Waarde") or "null")
            except json.JSONDecodeError:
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
        self.ws.write(TAB_STATE, ["Sleutel", "Waarde"], rows)
