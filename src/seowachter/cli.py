"""Opdrachtregel.

Productie (klanten uit het register, gebruikt door GitHub Actions):
  seowachter register-ids                 JSON-lijst van actieve klant-ID's
  seowachter run-id <ID>                  draai één klant uit het register
  seowachter koppelcheck [--alles]        controleer toegang en schrijf de status in het register

Losse configs en testen:
  seowachter check clients/                       valideer YAML-configs
  seowachter run clients/klant.yml --local out/   proefdraaien zonder Google, uitvoer als CSV
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from seowachter import installatie
from seowachter.config import ClientConfig, load_all, load_client
from seowachter.google import GoogleClient
from seowachter.runner import run_client
from seowachter.sinks import slack
from seowachter.sinks.local import LocalWorkspace
from seowachter.state import JsonState
from seowachter.sync import ST_ACCEPTED, ST_FIXED


def _register_id() -> str:
    rid = installatie.load()["register_sheet_id"]
    if not rid:
        raise SystemExit("register_sheet_id ontbreekt in installatie.yml")
    return rid


def _google() -> GoogleClient:
    g = GoogleClient.from_env()
    if not g:
        raise SystemExit("Geen toegang tot Google: draai setup/installeer.sh en vul installatie.yml")
    return g


_SLACK: dict[str, str] = {}


def _slack_token() -> str:
    """Slack-token uit de omgeving of uit het tabblad Geheimen van de beheersheet."""
    if "t" not in _SLACK:
        token = os.environ.get("SLACK_BOT_TOKEN", "")
        beheer = installatie.load()["beheer_sheet_id"]
        if not token and beheer:
            try:
                rows = _google().sheets_get(beheer, "'Geheimen'!A2:B20")
                token = {r[0]: (r[1] if len(r) > 1 else "") for r in rows if r}.get("slack_bot_token", "")
            except Exception as exc:
                print(f"  ! beheersheet niet leesbaar: {str(exc)[:120]}")
        _SLACK["t"] = token.strip()
    return _SLACK["t"]


def _notify(cfg: ClientConfig, report, local: bool, no_slack: bool) -> None:
    msg = slack.build_message(cfg, report.events, report.errors)
    if not msg:
        return
    token = "" if (local or no_slack) else _slack_token()
    if not (local or no_slack):
        if token and cfg.slack_channel_id:
            slack.send_bot(token, cfg.slack_channel_id, msg)
            return
        if cfg.slack_webhook:
            slack.send(cfg.slack_webhook, msg)
            return
    print("  Slack-bericht (niet verstuurd):\n    " + msg.replace("\n", "\n    "))


def run_config(cfg: ClientConfig, local: str | None = None, no_slack: bool = False):
    google = GoogleClient.from_env()
    if local:
        out = Path(local) / cfg.slug
        workspace, state = LocalWorkspace(out), JsonState(out / "_geheugen.json")
    else:
        if not (google and cfg.sheet_id):
            raise SystemExit(f"{cfg.slug}: geen service account of klantsheet; gebruik --local om proef te draaien")
        from seowachter.sinks.sheet import SheetState, SheetWorkspace

        workspace = SheetWorkspace(google, cfg.sheet_id, cfg.sheet_tab_id, cfg.intern_sheet_id)
        state = SheetState(workspace)
    report = run_client(cfg, workspace, state, google)
    print(report.summary())
    for err in report.errors:
        print(f"  ! {err}")
    _notify(cfg, report, bool(local), no_slack)
    return report, workspace


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="seowachter")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("installatie", help="controleer installatie.yml en geef waarden door aan GitHub Actions")
    sub.add_parser("register-ids")
    rid = sub.add_parser("run-id")
    rid.add_argument("id")
    rid.add_argument("--no-slack", action="store_true")
    kc = sub.add_parser("koppelcheck")
    kc.add_argument("--alles", action="store_true", help="ook klanten waarvan alles al OK is")
    c = sub.add_parser("check")
    c.add_argument("directory", nargs="?", default="clients")
    r = sub.add_parser("run")
    r.add_argument("config")
    r.add_argument("--local", metavar="MAP")
    r.add_argument("--no-slack", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "check":
        clients = load_all(args.directory)
        for cfg in clients:
            print(f"ok  {cfg.slug:25} {cfg.site}  mode={cfg.mode}")
        print(f"{len(clients)} klant(en) geldig")
        return 0

    if args.cmd == "installatie":
        cfg = installatie.load()
        todo = installatie.missing()
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as fh:
                fh.write(f"provider={cfg['workload_identity_provider']}\n")
                fh.write(f"service_account={cfg['service_account_email']}\n")
        if todo:
            print("::error::Installatie niet af. Ontbreekt in installatie.yml: " + "; ".join(todo))
            return 1
        print("Installatie compleet")
        return 0

    if args.cmd == "run":
        run_config(load_client(args.config), args.local, args.no_slack)
        return 0

    from seowachter.registry import Registry

    google = _google()
    reg = Registry(google, _register_id())

    if args.cmd == "register-ids":
        print(json.dumps([r.values["ID"] for r in reg.rows() if r.active and r.values.get("ID")]))
        return 0

    if args.cmd == "koppelcheck":
        from seowachter import koppelcheck

        n = koppelcheck.run(google, reg.id, only_new=not args.alles)
        print(f"{n} klant(en) gecontroleerd")
        return 0

    # run-id
    row = next((r for r in reg.rows() if r.values.get("ID") == args.id), None)
    if row is None or not row.active:
        print(f"{args.id}: niet gevonden of niet actief")
        return 0
    now = datetime.now(ZoneInfo("Europe/Amsterdam")).strftime("%Y-%m-%d %H:%M")
    try:
        report, workspace = run_config(row.to_config(), None, args.no_slack)
    except Exception as exc:
        reg.write_status(row, {"Laatste controle": f"{now} mislukt: {str(exc)[:150]}"})
        raise
    acties = workspace.read("Acties")
    open_n = sum(1 for a in acties if a.get("Status") not in (ST_FIXED, ST_ACCEPTED))
    reg.write_status(row, {
        "Laatste controle": now,
        "Open acties": str(open_n),
        "Te beoordelen": str(len(workspace.read("Te beoordelen"))),
    })
    return 0


if __name__ == "__main__":
    sys.exit(main())
