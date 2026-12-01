from pathlib import Path

import pytest

from seowachter.catalog import card_for, cards
from seowachter.config import load_client

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "seowachter"


def all_check_ids_in_code() -> set[str]:
    """Alle check_ids die de code kan opleveren: letterlijke Finding(...) plus de lijsten met check-typen."""
    import re

    from seowachter.checks.pages import PAGE_CHECKS
    from seowachter.checks.sitemaps import SAMPLED_CHECKS

    ids = set(PAGE_CHECKS) | set(SAMPLED_CHECKS)
    for p in SRC.rglob("*.py"):
        ids |= set(re.findall(r'Finding\(\s*"([a-z0-9_]+)"', p.read_text()))
    return ids


def test_elke_check_heeft_een_actiekaart():
    missing = all_check_ids_in_code() - set(cards())
    assert not missing, f"Actiekaart ontbreekt voor: {sorted(missing)}"


def test_geen_dubbel_koppelteken_in_klantteksten():
    # huisstijlregel van Follo
    for c in cards().values():
        for text in (c.titel, c.waarom, c.actie):
            assert "--" not in text, c.check_id


def test_onbekende_check_gaat_nooit_direct_naar_klant():
    assert card_for("iets_nieuws").intern is True


def test_voorbeeldconfig_is_geldig():
    cfg = load_client(ROOT / "clients" / "_voorbeeld.yml")
    assert cfg.mode == "review"


def test_config_weigert_onbekende_velden(tmp_path):
    p = tmp_path / "x.yml"
    p.write_text("name: X\nsite: https://x.nl\nsitemapz: []\n")
    with pytest.raises(ValueError, match="onbekende velden"):
        load_client(p)
