import shutil
from types import SimpleNamespace

import disk_check
from conftest import ROOT
from disk_check import problem


def test_disk_check_speaks_only_above_the_limit():
    assert problem(79, 100) is None and problem(83, 100) == "disk is 83 percent full, above 80"


def test_a_full_disk_under_the_landing_folder_fails_the_step(tmp_path, monkeypatch, capsys):
    asked = []

    def disk_usage(path):
        asked.append(path)
        return SimpleNamespace(used=83, total=100)

    monkeypatch.setenv("PLATFORM_LANDING_ROOT", str(tmp_path))
    monkeypatch.setattr(shutil, "disk_usage", disk_usage)
    assert disk_check.main([]) == 1
    assert asked == [str(tmp_path)] and "disk is 83 percent full, above 80" in capsys.readouterr().out


def test_shell_scripts_stop_on_the_first_error():
    scripts = list((ROOT / "ops").rglob("*.sh"))
    assert scripts
    for path in scripts:
        assert path.read_text(encoding="utf-8").splitlines()[1] == "set -euo pipefail", path.name
