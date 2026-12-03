"""Installatie zonder GitHub secrets of variables."""

from seowachter import cli, installatie


def _met(tmp_path, monkeypatch, body):
    f = tmp_path / "installatie.yml"
    f.write_text(body)
    monkeypatch.setattr(installatie, "FILE", f)
    monkeypatch.delenv("GOOGLE_SERVICE_ACCOUNT_JSON", raising=False)
    monkeypatch.delenv("REGISTER_SHEET_ID", raising=False)
    installatie.load.cache_clear()


def test_onvolledige_installatie_faalt_luid(tmp_path, monkeypatch, capsys):
    _met(tmp_path, monkeypatch, 'register_sheet_id: "abc"\n')
    out = tmp_path / "gh_out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert cli.main(["installatie"]) == 1
    assert "Installatie niet af" in capsys.readouterr().out


def test_complete_installatie_geeft_waarden_door(tmp_path, monkeypatch):
    _met(tmp_path, monkeypatch, 'register_sheet_id: "abc"\nservice_account_email: "w@p.iam.gserviceaccount.com"\n'
                                'workload_identity_provider: "projects/1/locations/global/workloadIdentityPools/github/providers/seo-wachter"\n')
    out = tmp_path / "gh_out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    assert cli.main(["installatie"]) == 0
    text = out.read_text()
    assert "provider=projects/1/" in text and "service_account=w@p.iam" in text


def test_repo_installatie_bevat_register_id():
    installatie.load.cache_clear()
    assert installatie.load()["register_sheet_id"]
