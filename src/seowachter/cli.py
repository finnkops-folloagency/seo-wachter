"""Opdrachtregel.

  seowachter check clients/                      valideer alle klantconfigs
  seowachter run clients/klant.yml --local out/  proefdraaien zonder Google, uitvoer als CSV
  seowachter run clients/klant.yml               productie: Google Sheet + Slack
  seowachter run-all clients/                    alle klanten (gebruikt door GitHub Actions)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from seowachter.config import load_all, load_client
from seowachter.google import GoogleClient
from seowachter.runner import run_client
from seowachter.sinks import slack
from seowachter.sinks.local import LocalWorkspace
from seowachter.state import JsonState


def _run_one(path: Path, local: str | None, no_slack: bool) -> int:
    cfg = load_client(path)
    google = GoogleClient.from_env()
    if local:
        out = Path(local) / cfg.slug
        workspace, state = LocalWorkspace(out), JsonState(out / "_geheugen.json")
    else:
        if not (google and cfg.sheet_id):
            print(f"{cfg.slug}: geen service account of sheet_id; gebruik --local om proef te draaien", file=sys.stderr)
            return 2
        from seowachter.sinks.sheet import SheetState, SheetWorkspace

        workspace = SheetWorkspace(google, cfg.sheet_id)
        state = SheetState(workspace)

    report = run_client(cfg, workspace, state, google)
    print(report.summary())
    for err in report.errors:
        print(f"  ! {err}")

    msg = slack.build_message(cfg, report.events, report.errors)
    if msg and cfg.slack_webhook and not no_slack and not local:
        slack.send(cfg.slack_webhook, msg)
    elif msg:
        print("  Slack-bericht (niet verstuurd):\n    " + msg.replace("\n", "\n    "))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="seowachter")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="valideer klantconfigs")
    c.add_argument("directory", nargs="?", default="clients")
    r = sub.add_parser("run", help="draai één klant")
    r.add_argument("config")
    r.add_argument("--local", metavar="MAP", help="schrijf naar CSV in plaats van Google Sheet")
    r.add_argument("--no-slack", action="store_true")
    ra = sub.add_parser("run-all", help="draai alle klanten")
    ra.add_argument("directory", nargs="?", default="clients")
    ra.add_argument("--no-slack", action="store_true")
    args = ap.parse_args(argv)

    if args.cmd == "check":
        clients = load_all(args.directory)
        for cfg in clients:
            print(f"ok  {cfg.slug:25} {cfg.site}  mode={cfg.mode}")
        print(f"{len(clients)} klant(en) geldig")
        return 0
    if args.cmd == "run":
        return _run_one(Path(args.config), args.local, args.no_slack)

    failures = 0
    for path in sorted(Path(args.directory).glob("*.yml")):
        if path.name.startswith("_"):
            continue
        try:
            failures += _run_one(path, None, args.no_slack) != 0
        except Exception as exc:  # één kapotte klant mag de rest niet tegenhouden
            failures += 1
            print(f"{path.stem}: FOUT {type(exc).__name__}: {exc}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
