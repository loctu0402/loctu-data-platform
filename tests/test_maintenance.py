import re
import shutil
from contextlib import contextmanager
from types import SimpleNamespace

import clone_test
import disk_check
import pytest
import sf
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


def test_each_request_of_the_dump_has_a_time_limit():
    script = (ROOT / "ops" / "maintenance" / "dump_metadata.sh").read_text(encoding="utf-8")
    assert re.findall(r"curl .*?--max-time (\d+)", script) == ["60", "600"] and script.count("curl ") == 2


@pytest.fixture
def warehouse(monkeypatch):
    calls = []

    @contextmanager
    def connect(role):
        calls.append(role)
        yield None

    monkeypatch.setattr(sf, "connect", connect)
    monkeypatch.setattr(sf, "scalar", lambda conn, sql: calls.append(sql))
    return calls


def test_production_replaces_both_test_databases_and_lets_the_loader_into_the_raw_one(warehouse, monkeypatch):
    monkeypatch.setenv("PLATFORM_ENV", "prod")
    assert clone_test.main([]) == 0
    assert warehouse == [
        "PLATFORM_TRANSFORMER",
        "create or replace database ANALYTICS_TEST clone ANALYTICS",
        "create or replace database RAW_TEST clone RAW",
        "grant usage on database RAW_TEST to role PLATFORM_LOADER",
    ]


@pytest.mark.parametrize("environment", ["test", None])
def test_only_production_may_replace_the_test_databases(warehouse, monkeypatch, capsys, environment):
    if environment:
        monkeypatch.setenv("PLATFORM_ENV", environment)
    else:
        monkeypatch.delenv("PLATFORM_ENV", raising=False)
    assert clone_test.main([]) == 1
    assert warehouse == [] and "PLATFORM_ENV is not prod" in capsys.readouterr().out
